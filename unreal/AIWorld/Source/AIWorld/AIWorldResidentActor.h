#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "AIWorldTypes.h"
#include "AIWorldResidentActor.generated.h"

class UCapsuleComponent;
class UStaticMeshComponent;
class UTextRenderComponent;
class UMaterialInterface;
class UMaterialInstanceDynamic;

/** Placeholder pawn-less actor for one resident: capsule + cylinder + floating texts. */
UCLASS()
class AIWORLD_API AAIWorldResidentActor : public AActor
{
	GENERATED_BODY()

public:
	AAIWorldResidentActor();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	/** Update name, colour and alive state from a snapshot. */
	UFUNCTION(BlueprintCallable, Category = "AIWorld")
	void ApplyResident(const FAIWorldResident& Resident);

	/** Walk (or teleport) towards a world location. */
	UFUNCTION(BlueprintCallable, Category = "AIWorld")
	void SetTargetLocation(const FVector& NewTarget, bool bTeleport);

	/** Show floating speech bubble text for a while. */
	UFUNCTION(BlueprintCallable, Category = "AIWorld")
	void ShowBubble(const FString& Text, float Seconds = 10.f);

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "AIWorld") FString ResidentId;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "AIWorld") FString CurrentDistrict;

	/** Optional base material with vector parameter "Color" (or "BaseColor"). Default: engine BasicShapeMaterial. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "AIWorld") TObjectPtr<UMaterialInterface> BaseMaterial;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "AIWorld") float VisualScale = 3.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "AIWorld") float WalkSpeed = 600.f;

protected:
	UPROPERTY(VisibleAnywhere) TObjectPtr<UCapsuleComponent> Capsule;
	UPROPERTY(VisibleAnywhere) TObjectPtr<UStaticMeshComponent> Mesh;
	UPROPERTY(VisibleAnywhere) TObjectPtr<UTextRenderComponent> NameText;
	UPROPERTY(VisibleAnywhere) TObjectPtr<UTextRenderComponent> ThoughtText;
	UPROPERTY(Transient) TObjectPtr<UMaterialInstanceDynamic> MID;

private:
	void SetColor(const FLinearColor& Color);

	FVector TargetLocation = FVector::ZeroVector;
	bool bHasTarget = false;
	float BubbleRemaining = 0.f;
};
