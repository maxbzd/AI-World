#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "Engine/TimerHandle.h"
#include "AIWorldTypes.h"
#include "AIWorldDirector.generated.h"

class AAIWorldResidentActor;
class UAIWorldSubsystem;
class UStaticMeshComponent;

/** Spawns one AAIWorldResidentActor per resident and keeps them in sync with the server. */
UCLASS()
class AIWORLD_API AAIWorldDirector : public AActor
{
	GENERATED_BODY()

public:
	AAIWorldDirector();

	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

	/** District id -> anchor in world units. Default: Kyiv, 1 km = 1000 uu, +X = north, +Y = east. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "AIWorld") TMap<FName, FVector> DistrictAnchors;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "AIWorld") TSubclassOf<AAIWorldResidentActor> ResidentClass;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "AIWorld") float SpreadRadius = 500.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "AIWorld") float BubbleSeconds = 10.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "AIWorld") bool bPlaceCameraOnStart = true;

	UFUNCTION() void HandleWorldState();
	UFUNCTION() void HandleEvents(const TArray<FAIWorldEvent>& Events);
	UFUNCTION() void HandleThought(const FString& ResidentId, const FString& Thought);

private:
	FVector ComputeTarget(const FAIWorldResident& R) const;
	void PlaceCamera();
	UAIWorldSubsystem* GetAIWorld() const;

	UPROPERTY(VisibleAnywhere) TObjectPtr<UStaticMeshComponent> Ground;
	UPROPERTY(Transient) TMap<FString, TObjectPtr<AAIWorldResidentActor>> Actors;
	FTimerHandle CameraTimer;
};
