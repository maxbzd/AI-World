#include "AIWorldResidentActor.h"

#include "Components/CapsuleComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/TextRenderComponent.h"
#include "Engine/StaticMesh.h"
#include "Materials/MaterialInterface.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Camera/PlayerCameraManager.h"
#include "Kismet/GameplayStatics.h"
#include "UObject/ConstructorHelpers.h"

AAIWorldResidentActor::AAIWorldResidentActor()
{
	PrimaryActorTick.bCanEverTick = true;

	Capsule = CreateDefaultSubobject<UCapsuleComponent>(TEXT("Capsule"));
	Capsule->InitCapsuleSize(30.f, 90.f);
	Capsule->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	RootComponent = Capsule;

	Mesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Mesh"));
	Mesh->SetupAttachment(RootComponent);
	Mesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	static ConstructorHelpers::FObjectFinder<UStaticMesh> CylinderAsset(TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
	if (CylinderAsset.Succeeded())
	{
		Mesh->SetStaticMesh(CylinderAsset.Object);
		Mesh->SetRelativeScale3D(FVector(0.6f, 0.6f, 1.8f));
	}

	NameText = CreateDefaultSubobject<UTextRenderComponent>(TEXT("NameText"));
	NameText->SetupAttachment(RootComponent);
	NameText->SetRelativeLocation(FVector(0.f, 0.f, 130.f));
	NameText->SetHorizontalAlignment(EHTA_Center);
	NameText->SetWorldSize(36.f);
	NameText->SetTextRenderColor(FColor::White);
	NameText->SetText(FText::FromString(TEXT("...")));

	ThoughtText = CreateDefaultSubobject<UTextRenderComponent>(TEXT("ThoughtText"));
	ThoughtText->SetupAttachment(RootComponent);
	ThoughtText->SetRelativeLocation(FVector(0.f, 0.f, 175.f));
	ThoughtText->SetHorizontalAlignment(EHTA_Center);
	ThoughtText->SetWorldSize(26.f);
	ThoughtText->SetTextRenderColor(FColor(255, 230, 120));
	ThoughtText->SetText(FText::GetEmpty());
}

void AAIWorldResidentActor::BeginPlay()
{
	Super::BeginPlay();

	SetActorScale3D(FVector(VisualScale));

	if (BaseMaterial)
	{
		MID = UMaterialInstanceDynamic::Create(BaseMaterial, this);
		if (MID)
		{
			Mesh->SetMaterial(0, MID);
		}
	}
	else
	{
		MID = Mesh->CreateAndSetMaterialInstanceDynamic(0);
	}
}

void AAIWorldResidentActor::SetColor(const FLinearColor& Color)
{
	if (MID)
	{
		MID->SetVectorParameterValue(TEXT("Color"), Color);
		MID->SetVectorParameterValue(TEXT("BaseColor"), Color);
	}
}

void AAIWorldResidentActor::ApplyResident(const FAIWorldResident& R)
{
	ResidentId = R.Id;
	CurrentDistrict = R.District;

	const FString Title = R.bAlive
		? FString::Printf(TEXT("%s (%s)"), *R.Name, *R.Profession)
		: FString::Printf(TEXT("+ %s"), *R.Name);
	NameText->SetText(FText::FromString(Title));

	if (!R.bAlive)
	{
		SetColor(FLinearColor(0.15f, 0.15f, 0.15f));
		return;
	}

	// Mood 0 -> red, 0.5 -> yellow, 1 -> green.
	const float M = FMath::Clamp(R.Mood, 0.f, 1.f);
	const FLinearColor Bad(0.9f, 0.1f, 0.1f);
	const FLinearColor Mid(0.95f, 0.85f, 0.1f);
	const FLinearColor Good(0.1f, 0.85f, 0.2f);
	SetColor(M < 0.5f ? FMath::Lerp(Bad, Mid, M * 2.f) : FMath::Lerp(Mid, Good, (M - 0.5f) * 2.f));
}

void AAIWorldResidentActor::SetTargetLocation(const FVector& NewTarget, bool bTeleport)
{
	TargetLocation = NewTarget;
	bHasTarget = true;
	if (bTeleport)
	{
		SetActorLocation(NewTarget);
	}
}

void AAIWorldResidentActor::ShowBubble(const FString& Text, float Seconds)
{
	ThoughtText->SetText(FText::FromString(Text.Left(120)));
	BubbleRemaining = Seconds;
}

void AAIWorldResidentActor::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (bHasTarget)
	{
		SetActorLocation(FMath::VInterpConstantTo(GetActorLocation(), TargetLocation, DeltaSeconds, WalkSpeed));
	}

	if (BubbleRemaining > 0.f)
	{
		BubbleRemaining -= DeltaSeconds;
		if (BubbleRemaining <= 0.f)
		{
			ThoughtText->SetText(FText::GetEmpty());
		}
	}

	// Billboard the texts towards the camera.
	if (const APlayerCameraManager* Cam = UGameplayStatics::GetPlayerCameraManager(this, 0))
	{
		const FVector CamLoc = Cam->GetCameraLocation();
		const FRotator FaceCam = (CamLoc - GetActorLocation()).Rotation();
		NameText->SetWorldRotation(FaceCam);
		ThoughtText->SetWorldRotation(FaceCam);
	}
}
