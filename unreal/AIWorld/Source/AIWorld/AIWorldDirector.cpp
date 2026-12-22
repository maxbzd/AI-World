#include "AIWorldDirector.h"
#include "AIWorld.h"
#include "AIWorldResidentActor.h"
#include "AIWorldSubsystem.h"

#include "Components/SceneComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "Engine/GameInstance.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/FloatingPawnMovement.h"
#include "TimerManager.h"
#include "Math/RandomStream.h"
#include "UObject/ConstructorHelpers.h"

AAIWorldDirector::AAIWorldDirector()
{
	PrimaryActorTick.bCanEverTick = false;

	USceneComponent* Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	RootComponent = Root;

	Ground = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Ground"));
	Ground->SetupAttachment(RootComponent);
	Ground->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	static ConstructorHelpers::FObjectFinder<UStaticMesh> PlaneAsset(TEXT("/Engine/BasicShapes/Plane.Plane"));
	if (PlaneAsset.Succeeded())
	{
		Ground->SetStaticMesh(PlaneAsset.Object);
		Ground->SetRelativeScale3D(FVector(400.f, 400.f, 1.f)); // 100 uu * 400 = 40 km at 1 km = 1000 uu
		Ground->SetRelativeLocation(FVector(0.f, 0.f, -5.f));
	}

	ResidentClass = AAIWorldResidentActor::StaticClass();

	// (east_km, north_km) relative to Maidan, converted to X = north, Y = east, 1 km = 1000 uu.
	auto Anchor = [](double EastKm, double NorthKm) { return FVector(NorthKm * 1000.0, EastKm * 1000.0, 90.0); };
	DistrictAnchors.Add(TEXT("pecherskyi"), Anchor(1.5, -2.0));
	DistrictAnchors.Add(TEXT("shevchenkivskyi"), Anchor(-3.5, 2.0));
	DistrictAnchors.Add(TEXT("podilskyi"), Anchor(0.5, 4.0));
	DistrictAnchors.Add(TEXT("holosiivskyi"), Anchor(-1.0, -8.0));
	DistrictAnchors.Add(TEXT("solomianskyi"), Anchor(-8.0, -1.0));
	DistrictAnchors.Add(TEXT("obolonskyi"), Anchor(-1.0, 11.0));
	DistrictAnchors.Add(TEXT("dniprovskyi"), Anchor(7.0, 0.5));   // left bank (east of the Dnipro)
	DistrictAnchors.Add(TEXT("darnytskyi"), Anchor(10.0, -3.5));  // left bank
	DistrictAnchors.Add(TEXT("sviatoshynskyi"), Anchor(-13.0, 2.0));
	DistrictAnchors.Add(TEXT("desnianskyi"), Anchor(10.0, 10.0)); // left bank
}

UAIWorldSubsystem* AAIWorldDirector::GetAIWorld() const
{
	if (const UWorld* World = GetWorld())
	{
		if (UGameInstance* GI = World->GetGameInstance())
		{
			return GI->GetSubsystem<UAIWorldSubsystem>();
		}
	}
	return nullptr;
}

void AAIWorldDirector::BeginPlay()
{
	Super::BeginPlay();

	if (UAIWorldSubsystem* Sub = GetAIWorld())
	{
		Sub->OnWorldState.AddDynamic(this, &AAIWorldDirector::HandleWorldState);
		Sub->OnEvents.AddDynamic(this, &AAIWorldDirector::HandleEvents);
		Sub->OnResidentThought.AddDynamic(this, &AAIWorldDirector::HandleThought);
		if (Sub->bWorldLoaded)
		{
			HandleWorldState();
		}
	}
	else
	{
		UE_LOG(LogAIWorld, Warning, TEXT("AIWorldSubsystem not found"));
	}

	if (bPlaceCameraOnStart)
	{
		GetWorldTimerManager().SetTimer(CameraTimer, this, &AAIWorldDirector::PlaceCamera, 0.5f, false);
	}
}

void AAIWorldDirector::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	if (UAIWorldSubsystem* Sub = GetAIWorld())
	{
		Sub->OnWorldState.RemoveDynamic(this, &AAIWorldDirector::HandleWorldState);
		Sub->OnEvents.RemoveDynamic(this, &AAIWorldDirector::HandleEvents);
		Sub->OnResidentThought.RemoveDynamic(this, &AAIWorldDirector::HandleThought);
	}
	Super::EndPlay(EndPlayReason);
}

void AAIWorldDirector::PlaceCamera()
{
	UWorld* World = GetWorld();
	APlayerController* PC = World ? World->GetFirstPlayerController() : nullptr;
	APawn* Pawn = PC ? PC->GetPawn() : nullptr;
	if (!Pawn)
	{
		return;
	}
	Pawn->SetActorLocation(FVector(-7000.0, 2000.0, 11000.0));
	PC->SetControlRotation(FRotator(-55.0, 0.0, 0.0)); // looking north, tilted down
	if (UFloatingPawnMovement* Move = Cast<UFloatingPawnMovement>(Pawn->GetMovementComponent()))
	{
		Move->MaxSpeed = 8000.f;
		Move->Acceleration = 16000.f;
		Move->Deceleration = 16000.f;
	}
}

FVector AAIWorldDirector::ComputeTarget(const FAIWorldResident& R) const
{
	FVector Anchor = FVector(0.0, 0.0, 90.0);
	if (const FVector* Found = DistrictAnchors.Find(FName(*R.District.ToLower())))
	{
		Anchor = *Found;
	}
	FRandomStream Stream(static_cast<int32>(GetTypeHash(R.Id)));
	const float Angle = Stream.FRandRange(0.f, 2.f * PI);
	const float Radius = FMath::Sqrt(Stream.FRand()) * SpreadRadius;
	return Anchor + FVector(FMath::Cos(Angle) * Radius, FMath::Sin(Angle) * Radius, 0.0);
}

void AAIWorldDirector::HandleWorldState()
{
	UAIWorldSubsystem* Sub = GetAIWorld();
	UWorld* World = GetWorld();
	if (!Sub || !World || !*ResidentClass)
	{
		return;
	}

	// Remove actors of residents that no longer exist.
	for (auto It = Actors.CreateIterator(); It; ++It)
	{
		if (!Sub->Residents.Contains(It.Key()))
		{
			if (It.Value())
			{
				It.Value()->Destroy();
			}
			It.RemoveCurrent();
		}
	}

	for (const TPair<FString, FAIWorldResident>& Pair : Sub->Residents)
	{
		const FAIWorldResident& R = Pair.Value;
		const FVector Target = ComputeTarget(R);

		TObjectPtr<AAIWorldResidentActor>* Existing = Actors.Find(R.Id);
		AAIWorldResidentActor* Actor = Existing ? Existing->Get() : nullptr;
		if (!Actor)
		{
			FActorSpawnParameters Params;
			Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
			Actor = World->SpawnActor<AAIWorldResidentActor>(ResidentClass, Target, FRotator::ZeroRotator, Params);
			if (!Actor)
			{
				continue;
			}
			Actors.Add(R.Id, Actor);
			Actor->SetTargetLocation(Target, true);
			Actor->ApplyResident(R);
			if (!R.LastThought.IsEmpty())
			{
				Actor->ShowBubble(R.LastThought, BubbleSeconds);
			}
			continue;
		}

		const bool bDistrictChanged = !Actor->CurrentDistrict.Equals(R.District, ESearchCase::IgnoreCase);
		Actor->ApplyResident(R);
		if (bDistrictChanged)
		{
			Actor->SetTargetLocation(Target, false); // walks to the new district
		}
	}
}

void AAIWorldDirector::HandleThought(const FString& ResidentId, const FString& Thought)
{
	if (TObjectPtr<AAIWorldResidentActor>* Found = Actors.Find(ResidentId))
	{
		if (AAIWorldResidentActor* Actor = Found->Get())
		{
			Actor->ShowBubble(Thought, BubbleSeconds);
		}
	}
}

void AAIWorldDirector::HandleEvents(const TArray<FAIWorldEvent>& Events)
{
	for (const FAIWorldEvent& E : Events)
	{
		if (E.Kind == TEXT("reflected"))
		{
			continue; // handled by HandleThought
		}
		TObjectPtr<AAIWorldResidentActor>* Found = Actors.Find(E.ResidentId);
		AAIWorldResidentActor* Actor = Found ? Found->Get() : nullptr;
		if (!Actor)
		{
			continue;
		}
		if (E.Kind == TEXT("action_resolved") || E.Kind == TEXT("distress") || E.Kind == TEXT("died") || E.Kind == TEXT("payday"))
		{
			Actor->ShowBubble(E.Kind == TEXT("action_resolved") ? E.Summary : E.Kind, BubbleSeconds);
		}
	}
}
