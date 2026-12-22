#pragma once

#include "CoreMinimal.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "Engine/TimerHandle.h"
#include "AIWorldTypes.h"
#include "AIWorldSubsystem.generated.h"

class IWebSocket;
class FJsonObject;

DECLARE_DYNAMIC_MULTICAST_DELEGATE(FAIWorldStateSignature);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FAIWorldEventsSignature, const TArray<FAIWorldEvent>&, Events);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FAIWorldThoughtSignature, const FString&, ResidentId, const FString&, Thought);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FAIWorldRunStateSignature, bool, bRunning);

/**
 * Talks to the AI World server: HTTP snapshot + events, WebSocket push, POST /api/run.
 * Lives for the lifetime of the GameInstance.
 */
UCLASS()
class AIWORLD_API UAIWorldSubsystem : public UGameInstanceSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;

	/** Fired after every successful GET /api/world. */
	UPROPERTY(BlueprintAssignable, Category = "AIWorld") FAIWorldStateSignature OnWorldState;
	/** Fired with each new batch of events (not for the silent history sync at startup). */
	UPROPERTY(BlueprintAssignable, Category = "AIWorld") FAIWorldEventsSignature OnEvents;
	/** Fired for each `reflected` event. */
	UPROPERTY(BlueprintAssignable, Category = "AIWorld") FAIWorldThoughtSignature OnResidentThought;
	UPROPERTY(BlueprintAssignable, Category = "AIWorld") FAIWorldRunStateSignature OnRunState;

	UFUNCTION(BlueprintCallable, Category = "AIWorld") void SetServerUrl(const FString& NewUrl);
	UFUNCTION(BlueprintCallable, Category = "AIWorld") void RefreshWorld();
	UFUNCTION(BlueprintCallable, Category = "AIWorld") void RunDays(int32 Days);
	UFUNCTION(BlueprintCallable, Category = "AIWorld") void RunMonths(int32 Months);
	UFUNCTION(BlueprintCallable, Category = "AIWorld") void RunUntil(const FString& IsoDate);

	UFUNCTION(BlueprintCallable, Category = "AIWorld") void GetResidents(TArray<FAIWorldResident>& Out) const;
	UFUNCTION(BlueprintCallable, Category = "AIWorld") bool GetResident(const FString& Id, FAIWorldResident& Out) const;

	/** Base URL, e.g. http://127.0.0.1:8787 (config: DefaultGame.ini [AIWorld] ServerUrl, or -AIWorldServer=...). */
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString ServerUrl = TEXT("http://127.0.0.1:8787");

	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Date;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Digest;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") bool bWorldLoaded = false;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") bool bWebSocketConnected = false;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") bool bRunning = false;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") TArray<FString> RecentLog;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString LastError;

	/** Resident id -> resident. Read-only for consumers. */
	TMap<FString, FAIWorldResident> Residents;
	/** District id -> display name. */
	TMap<FString, FString> DistrictNames;

private:
	FString MakeUrl(const FString& Path) const;
	void AddLog(const FString& Line);
	void ApplyWorldJson(const TSharedPtr<FJsonObject>& Root);
	void FetchEvents(bool bSilent);
	bool IngestEvent(const FAIWorldEvent& Event, bool bSilent);
	void PostRun(const FString& JsonBody);
	void ConnectWebSocket();
	void ScheduleWsReconnect();
	void CloseWebSocket();
	void HandleWsMessage(const FString& Message);
	void ScheduleWorldRetry();

	TSharedPtr<IWebSocket> WebSocket;
	FTimerHandle WsReconnectTimer;
	FTimerHandle WorldRetryTimer;

	int64 LastSeq = 0;
	bool bRefreshingWorld = false;
	bool bFetchingEvents = false;
	bool bEventsDirty = false;
	bool bInitialEventSyncDone = false;
	bool bShuttingDown = false;
	int32 EventPageGuard = 0;
	TArray<FAIWorldEvent> PendingBatch;
};
