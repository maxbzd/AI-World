#include "AIWorldSubsystem.h"
#include "AIWorld.h"

#include "Engine/GameInstance.h"
#include "TimerManager.h"
#include "Async/Async.h"
#include "HttpModule.h"
#include "Interfaces/IHttpRequest.h"
#include "Interfaces/IHttpResponse.h"
#include "WebSocketsModule.h"
#include "IWebSocket.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "Misc/CommandLine.h"
#include "Misc/ConfigCacheIni.h"
#include "Misc/Parse.h"

namespace
{
	FString JsonValueToIdString(const TSharedPtr<FJsonValue>& V)
	{
		if (!V.IsValid())
		{
			return FString();
		}
		if (V->Type == EJson::String)
		{
			return V->AsString();
		}
		if (V->Type == EJson::Number)
		{
			return FString::Printf(TEXT("%lld"), static_cast<int64>(V->AsNumber()));
		}
		return FString();
	}

	FString GetStr(const TSharedPtr<FJsonObject>& O, const TCHAR* Field)
	{
		if (!O.IsValid())
		{
			return FString();
		}
		return JsonValueToIdString(O->TryGetField(Field));
	}

	double GetNum(const TSharedPtr<FJsonObject>& O, const TCHAR* Field, double Default)
	{
		double D = Default;
		if (O.IsValid() && O->TryGetNumberField(Field, D))
		{
			return D;
		}
		return Default;
	}

	float Norm01(double V)
	{
		if (V < 0.0)
		{
			V = (V + 1.0) * 0.5; // assume -1..1
		}
		else if (V > 1.5)
		{
			V /= 100.0; // assume 0..100
		}
		return static_cast<float>(FMath::Clamp(V, 0.0, 1.0));
	}

	FString SerializeObject(const TSharedPtr<FJsonObject>& O)
	{
		FString Out;
		if (O.IsValid())
		{
			TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Out);
			FJsonSerializer::Serialize(O.ToSharedRef(), Writer);
		}
		return Out;
	}

	FAIWorldResident ParseResident(const TSharedPtr<FJsonObject>& O)
	{
		FAIWorldResident R;
		R.Id = GetStr(O, TEXT("id"));
		R.Name = GetStr(O, TEXT("name"));
		R.Sex = GetStr(O, TEXT("sex"));
		R.Age = static_cast<int32>(GetNum(O, TEXT("age"), 0));
		bool bAlive = true;
		if (O->TryGetBoolField(TEXT("alive"), bAlive))
		{
			R.bAlive = bAlive;
		}
		R.District = GetStr(O, TEXT("district"));
		R.Profession = GetStr(O, TEXT("profession"));
		R.CashUah = GetNum(O, TEXT("cash_uah"), 0);
		R.WageUah = GetNum(O, TEXT("wage_uah"), 0);
		R.Lifestyle = GetStr(O, TEXT("lifestyle"));

		const TSharedPtr<FJsonObject>* Body = nullptr;
		if (O->TryGetObjectField(TEXT("body"), Body) && Body && Body->IsValid())
		{
			R.Health = Norm01(GetNum(*Body, TEXT("health"), 1.0));
			R.Energy = Norm01(GetNum(*Body, TEXT("energy"), 1.0));
			R.Fitness = Norm01(GetNum(*Body, TEXT("fitness"), 0.5));
			R.Appearance = Norm01(GetNum(*Body, TEXT("appearance"), 0.5));
			R.Mood = Norm01(GetNum(*Body, TEXT("mood"), 0.5));
		}

		const TArray<TSharedPtr<FJsonValue>>* Diary = nullptr;
		if (O->TryGetArrayField(TEXT("diary"), Diary) && Diary)
		{
			for (const TSharedPtr<FJsonValue>& V : *Diary)
			{
				if (V.IsValid() && V->Type == EJson::String)
				{
					R.Diary.Add(V->AsString());
				}
			}
		}
		return R;
	}

	FAIWorldEvent ParseEvent(const TSharedPtr<FJsonObject>& O)
	{
		FAIWorldEvent E;
		E.Seq = static_cast<int64>(GetNum(O, TEXT("seq"), 0));
		E.T = GetNum(O, TEXT("t"), 0);
		E.Date = GetStr(O, TEXT("date"));
		E.Kind = GetStr(O, TEXT("kind"));
		E.Subject = GetStr(O, TEXT("subject"));

		const TSharedPtr<FJsonObject>* Payload = nullptr;
		if (O->TryGetObjectField(TEXT("payload"), Payload) && Payload && Payload->IsValid())
		{
			E.PayloadJson = SerializeObject(*Payload);
			E.ResidentId = GetStr(*Payload, TEXT("id"));

			if (E.Kind == TEXT("reflected"))
			{
				E.Summary = GetStr(*Payload, TEXT("thought"));
				if (E.Summary.IsEmpty())
				{
					E.Summary = GetStr(*Payload, TEXT("reason"));
				}
			}
			else if (E.Kind == TEXT("action_resolved"))
			{
				E.Summary = GetStr(*Payload, TEXT("intent"));
				const TArray<TSharedPtr<FJsonValue>>* Actions = nullptr;
				if ((*Payload)->TryGetArrayField(TEXT("actions"), Actions) && Actions && Actions->Num() > 0)
				{
					const TSharedPtr<FJsonObject>* First = nullptr;
					if ((*Actions)[0].IsValid() && (*Actions)[0]->TryGetObject(First) && First && First->IsValid())
					{
						const FString Note = GetStr(*First, TEXT("note"));
						if (!Note.IsEmpty())
						{
							E.Summary += E.Summary.IsEmpty() ? Note : (TEXT(" - ") + Note);
						}
					}
				}
			}
		}
		if (E.ResidentId.IsEmpty())
		{
			E.ResidentId = E.Subject;
		}
		if (E.Summary.IsEmpty())
		{
			E.Summary = E.Kind;
		}
		return E;
	}
}

void UAIWorldSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);

	FString Url;
	if (GConfig && GConfig->GetString(TEXT("AIWorld"), TEXT("ServerUrl"), Url, GGameIni) && !Url.IsEmpty())
	{
		ServerUrl = Url;
	}
	FString CmdUrl;
	if (FParse::Value(FCommandLine::Get(), TEXT("AIWorldServer="), CmdUrl) && !CmdUrl.IsEmpty())
	{
		ServerUrl = CmdUrl;
	}
	while (ServerUrl.EndsWith(TEXT("/")))
	{
		ServerUrl.LeftChopInline(1);
	}

	UE_LOG(LogAIWorld, Log, TEXT("AIWorld server: %s"), *ServerUrl);
	RefreshWorld();
	ConnectWebSocket();
}

void UAIWorldSubsystem::Deinitialize()
{
	bShuttingDown = true;
	if (UGameInstance* GI = GetGameInstance())
	{
		GI->GetTimerManager().ClearTimer(WsReconnectTimer);
		GI->GetTimerManager().ClearTimer(WorldRetryTimer);
	}
	CloseWebSocket();
	Super::Deinitialize();
}

void UAIWorldSubsystem::SetServerUrl(const FString& NewUrl)
{
	ServerUrl = NewUrl;
	while (ServerUrl.EndsWith(TEXT("/")))
	{
		ServerUrl.LeftChopInline(1);
	}
	bWorldLoaded = false;
	bInitialEventSyncDone = false;
	LastSeq = 0;
	CloseWebSocket();
	RefreshWorld();
	ConnectWebSocket();
}

FString UAIWorldSubsystem::MakeUrl(const FString& Path) const
{
	return ServerUrl + Path;
}

void UAIWorldSubsystem::AddLog(const FString& Line)
{
	RecentLog.Add(Line);
	while (RecentLog.Num() > 8)
	{
		RecentLog.RemoveAt(0);
	}
}

void UAIWorldSubsystem::GetResidents(TArray<FAIWorldResident>& Out) const
{
	Residents.GenerateValueArray(Out);
}

bool UAIWorldSubsystem::GetResident(const FString& Id, FAIWorldResident& Out) const
{
	if (const FAIWorldResident* Found = Residents.Find(Id))
	{
		Out = *Found;
		return true;
	}
	return false;
}

// ---------------------------------------------------------------- HTTP

void UAIWorldSubsystem::RefreshWorld()
{
	if (bRefreshingWorld)
	{
		return;
	}
	bRefreshingWorld = true;

	TWeakObjectPtr<UAIWorldSubsystem> WeakThis(this);
	TSharedRef<IHttpRequest, ESPMode::ThreadSafe> Request = FHttpModule::Get().CreateRequest();
	Request->SetURL(MakeUrl(TEXT("/api/world")));
	Request->SetVerb(TEXT("GET"));
	Request->OnProcessRequestComplete().BindLambda(
		[WeakThis](FHttpRequestPtr Req, FHttpResponsePtr Resp, bool bSucceeded)
		{
			UAIWorldSubsystem* Self = WeakThis.Get();
			if (!Self)
			{
				return;
			}
			Self->bRefreshingWorld = false;

			if (!bSucceeded || !Resp.IsValid() || Resp->GetResponseCode() != 200)
			{
				Self->LastError = TEXT("GET /api/world failed");
				if (!Self->bWorldLoaded)
				{
					Self->ScheduleWorldRetry();
				}
				return;
			}

			TSharedPtr<FJsonObject> Root;
			TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Resp->GetContentAsString());
			if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid())
			{
				Self->LastError = TEXT("GET /api/world: bad JSON");
				return;
			}
			Self->LastError.Reset();
			Self->ApplyWorldJson(Root);

			if (!Self->bInitialEventSyncDone)
			{
				Self->bInitialEventSyncDone = true;
				Self->FetchEvents(true); // silent history sync
			}
		});
	Request->ProcessRequest();
}

void UAIWorldSubsystem::ScheduleWorldRetry()
{
	if (bShuttingDown)
	{
		return;
	}
	if (UGameInstance* GI = GetGameInstance())
	{
		GI->GetTimerManager().SetTimer(WorldRetryTimer, this, &UAIWorldSubsystem::RefreshWorld, 3.0f, false);
	}
}

void UAIWorldSubsystem::ApplyWorldJson(const TSharedPtr<FJsonObject>& Root)
{
	Date = GetStr(Root, TEXT("date"));
	Digest = GetStr(Root, TEXT("digest"));

	const TArray<TSharedPtr<FJsonValue>>* Districts = nullptr;
	if (Root->TryGetArrayField(TEXT("districts"), Districts) && Districts)
	{
		DistrictNames.Reset();
		for (const TSharedPtr<FJsonValue>& V : *Districts)
		{
			const TSharedPtr<FJsonObject>* Obj = nullptr;
			if (V.IsValid() && V->TryGetObject(Obj) && Obj && Obj->IsValid())
			{
				DistrictNames.Add(GetStr(*Obj, TEXT("id")), GetStr(*Obj, TEXT("name")));
			}
		}
	}

	const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
	if (Root->TryGetArrayField(TEXT("residents"), Arr) && Arr)
	{
		TMap<FString, FAIWorldResident> NewMap;
		for (const TSharedPtr<FJsonValue>& V : *Arr)
		{
			const TSharedPtr<FJsonObject>* Obj = nullptr;
			if (V.IsValid() && V->TryGetObject(Obj) && Obj && Obj->IsValid())
			{
				FAIWorldResident R = ParseResident(*Obj);
				if (R.Id.IsEmpty())
				{
					continue;
				}
				if (const FAIWorldResident* Old = Residents.Find(R.Id))
				{
					R.LastThought = Old->LastThought;
				}
				else if (R.Diary.Num() > 0)
				{
					R.LastThought = R.Diary.Last();
				}
				NewMap.Add(R.Id, MoveTemp(R));
			}
		}
		Residents = MoveTemp(NewMap);
	}

	bWorldLoaded = true;
	OnWorldState.Broadcast();
}

void UAIWorldSubsystem::FetchEvents(bool bSilent)
{
	if (bFetchingEvents)
	{
		bEventsDirty = true;
		return;
	}
	bFetchingEvents = true;

	const int32 Limit = 500;
	const FString Url = MakeUrl(FString::Printf(TEXT("/api/events?after=%lld&limit=%d"), LastSeq, Limit));

	TWeakObjectPtr<UAIWorldSubsystem> WeakThis(this);
	TSharedRef<IHttpRequest, ESPMode::ThreadSafe> Request = FHttpModule::Get().CreateRequest();
	Request->SetURL(Url);
	Request->SetVerb(TEXT("GET"));
	Request->OnProcessRequestComplete().BindLambda(
		[WeakThis, bSilent, Limit](FHttpRequestPtr Req, FHttpResponsePtr Resp, bool bSucceeded)
		{
			UAIWorldSubsystem* Self = WeakThis.Get();
			if (!Self)
			{
				return;
			}
			Self->bFetchingEvents = false;

			int32 Count = 0;
			if (bSucceeded && Resp.IsValid() && Resp->GetResponseCode() == 200)
			{
				TSharedPtr<FJsonObject> Root;
				TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Resp->GetContentAsString());
				if (FJsonSerializer::Deserialize(Reader, Root) && Root.IsValid())
				{
					const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
					if (Root->TryGetArrayField(TEXT("events"), Arr) && Arr)
					{
						for (const TSharedPtr<FJsonValue>& V : *Arr)
						{
							const TSharedPtr<FJsonObject>* Obj = nullptr;
							if (V.IsValid() && V->TryGetObject(Obj) && Obj && Obj->IsValid())
							{
								++Count;
								const FAIWorldEvent E = ParseEvent(*Obj);
								if (Self->IngestEvent(E, bSilent) && !bSilent)
								{
									Self->PendingBatch.Add(E);
								}
							}
						}
					}
					if (Count < Limit)
					{
						const int64 ServerLast = static_cast<int64>(GetNum(Root, TEXT("last_seq"), 0));
						Self->LastSeq = FMath::Max(Self->LastSeq, ServerLast);
					}
				}
			}
			else
			{
				Self->LastError = TEXT("GET /api/events failed");
			}

			// More pages?
			if (Count >= Limit && Self->EventPageGuard < 50)
			{
				++Self->EventPageGuard;
				Self->FetchEvents(bSilent);
				return;
			}
			Self->EventPageGuard = 0;

			if (Self->PendingBatch.Num() > 0)
			{
				TArray<FAIWorldEvent> Batch = MoveTemp(Self->PendingBatch);
				Self->PendingBatch.Reset();
				Self->OnEvents.Broadcast(Batch);
			}
			if (Self->bEventsDirty)
			{
				Self->bEventsDirty = false;
				Self->FetchEvents(false);
			}
		});
	Request->ProcessRequest();
}

bool UAIWorldSubsystem::IngestEvent(const FAIWorldEvent& Event, bool bSilent)
{
	if (Event.Seq <= LastSeq)
	{
		return false;
	}
	LastSeq = Event.Seq;

	if (Event.Kind == TEXT("reflected"))
	{
		if (FAIWorldResident* R = Residents.Find(Event.ResidentId))
		{
			R->LastThought = Event.Summary;
		}
		if (!bSilent)
		{
			OnResidentThought.Broadcast(Event.ResidentId, Event.Summary);
		}
	}
	else if (Event.Kind == TEXT("died"))
	{
		if (FAIWorldResident* R = Residents.Find(Event.ResidentId))
		{
			R->bAlive = false;
		}
	}

	if (!bSilent)
	{
		const FAIWorldResident* R = Residents.Find(Event.ResidentId);
		const FString Who = R ? R->Name : Event.ResidentId;
		AddLog(FString::Printf(TEXT("%s [%s] %s: %s"), *Event.Date, *Event.Kind, *Who, *Event.Summary));
	}
	return true;
}

void UAIWorldSubsystem::RunDays(int32 Days)
{
	PostRun(FString::Printf(TEXT("{\"days\":%d}"), Days));
}

void UAIWorldSubsystem::RunMonths(int32 Months)
{
	PostRun(FString::Printf(TEXT("{\"months\":%d}"), Months));
}

void UAIWorldSubsystem::RunUntil(const FString& IsoDate)
{
	PostRun(FString::Printf(TEXT("{\"until\":\"%s\"}"), *IsoDate));
}

void UAIWorldSubsystem::PostRun(const FString& JsonBody)
{
	AddLog(FString::Printf(TEXT("POST /api/run %s"), *JsonBody));

	TWeakObjectPtr<UAIWorldSubsystem> WeakThis(this);
	TSharedRef<IHttpRequest, ESPMode::ThreadSafe> Request = FHttpModule::Get().CreateRequest();
	Request->SetURL(MakeUrl(TEXT("/api/run")));
	Request->SetVerb(TEXT("POST"));
	Request->SetHeader(TEXT("Content-Type"), TEXT("application/json"));
	Request->SetContentAsString(JsonBody);
	Request->OnProcessRequestComplete().BindLambda(
		[WeakThis](FHttpRequestPtr Req, FHttpResponsePtr Resp, bool bSucceeded)
		{
			UAIWorldSubsystem* Self = WeakThis.Get();
			if (!Self)
			{
				return;
			}
			if (!bSucceeded || !Resp.IsValid())
			{
				Self->AddLog(TEXT("run: request failed"));
				return;
			}
			Self->AddLog(FString::Printf(TEXT("run: HTTP %d"), Resp->GetResponseCode()));
			// The run may be synchronous or asynchronous; refresh either way.
			Self->RefreshWorld();
			Self->FetchEvents(false);
		});
	Request->ProcessRequest();
}

// ---------------------------------------------------------------- WebSocket

void UAIWorldSubsystem::ConnectWebSocket()
{
	if (bShuttingDown)
	{
		return;
	}
	CloseWebSocket();

	FString WsUrl = ServerUrl;
	if (WsUrl.StartsWith(TEXT("https://")))
	{
		WsUrl = TEXT("wss://") + WsUrl.RightChop(8);
	}
	else if (WsUrl.StartsWith(TEXT("http://")))
	{
		WsUrl = TEXT("ws://") + WsUrl.RightChop(7);
	}
	WsUrl += TEXT("/ws");

	WebSocket = FWebSocketsModule::Get().CreateWebSocket(WsUrl);

	TWeakObjectPtr<UAIWorldSubsystem> WeakThis(this);

	WebSocket->OnConnected().AddLambda([WeakThis]()
	{
		AsyncTask(ENamedThreads::GameThread, [WeakThis]()
		{
			if (UAIWorldSubsystem* Self = WeakThis.Get())
			{
				Self->bWebSocketConnected = true;
				Self->AddLog(TEXT("WebSocket connected"));
			}
		});
	});

	WebSocket->OnConnectionError().AddLambda([WeakThis](const FString& Error)
	{
		AsyncTask(ENamedThreads::GameThread, [WeakThis, Error]()
		{
			if (UAIWorldSubsystem* Self = WeakThis.Get())
			{
				Self->bWebSocketConnected = false;
				Self->LastError = FString::Printf(TEXT("WS error: %s"), *Error);
				Self->ScheduleWsReconnect();
			}
		});
	});

	WebSocket->OnClosed().AddLambda([WeakThis](int32 StatusCode, const FString& Reason, bool bWasClean)
	{
		AsyncTask(ENamedThreads::GameThread, [WeakThis]()
		{
			if (UAIWorldSubsystem* Self = WeakThis.Get())
			{
				Self->bWebSocketConnected = false;
				Self->ScheduleWsReconnect();
			}
		});
	});

	WebSocket->OnMessage().AddLambda([WeakThis](const FString& Message)
	{
		AsyncTask(ENamedThreads::GameThread, [WeakThis, Message]()
		{
			if (UAIWorldSubsystem* Self = WeakThis.Get())
			{
				Self->HandleWsMessage(Message);
			}
		});
	});

	WebSocket->Connect();
}

void UAIWorldSubsystem::ScheduleWsReconnect()
{
	if (bShuttingDown)
	{
		return;
	}
	if (UGameInstance* GI = GetGameInstance())
	{
		FTimerManager& TM = GI->GetTimerManager();
		if (!TM.IsTimerActive(WsReconnectTimer))
		{
			TM.SetTimer(WsReconnectTimer, this, &UAIWorldSubsystem::ConnectWebSocket, 3.0f, false);
		}
	}
}

void UAIWorldSubsystem::CloseWebSocket()
{
	if (WebSocket.IsValid())
	{
		WebSocket->OnConnected().Clear();
		WebSocket->OnConnectionError().Clear();
		WebSocket->OnClosed().Clear();
		WebSocket->OnMessage().Clear();
		if (WebSocket->IsConnected())
		{
			WebSocket->Close();
		}
		WebSocket.Reset();
	}
	bWebSocketConnected = false;
}

void UAIWorldSubsystem::HandleWsMessage(const FString& Message)
{
	TSharedPtr<FJsonObject> Root;
	TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Message);
	if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid())
	{
		return;
	}
	const FString Type = GetStr(Root, TEXT("type"));

	if (Type == TEXT("hello"))
	{
		if (!bWorldLoaded)
		{
			RefreshWorld();
		}
	}
	else if (Type == TEXT("run_started"))
	{
		bRunning = true;
		AddLog(TEXT("run started"));
		OnRunState.Broadcast(true);
	}
	else if (Type == TEXT("events"))
	{
		FetchEvents(false); // dedup by seq
	}
	else if (Type == TEXT("state"))
	{
		RefreshWorld();
	}
	else if (Type == TEXT("run_finished"))
	{
		bRunning = false;
		AddLog(TEXT("run finished"));
		OnRunState.Broadcast(false);
		RefreshWorld();
		FetchEvents(false);
	}
}
