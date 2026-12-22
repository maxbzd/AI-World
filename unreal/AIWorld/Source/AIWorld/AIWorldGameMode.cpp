#include "AIWorldGameMode.h"
#include "AIWorldDirector.h"
#include "AIWorldHUD.h"

#include "EngineUtils.h"
#include "Engine/World.h"
#include "GameFramework/SpectatorPawn.h"

AAIWorldGameMode::AAIWorldGameMode()
{
	DefaultPawnClass = ASpectatorPawn::StaticClass();
	HUDClass = AAIWorldHUD::StaticClass();
}

void AAIWorldGameMode::StartPlay()
{
	Super::StartPlay();

	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}
	for (TActorIterator<AAIWorldDirector> It(World); It; ++It)
	{
		return; // a Director is already placed in the level
	}
	World->SpawnActor<AAIWorldDirector>(FVector::ZeroVector, FRotator::ZeroRotator);
}
