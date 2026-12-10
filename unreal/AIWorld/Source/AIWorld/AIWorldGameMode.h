#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "AIWorldGameMode.generated.h"

/** Default game mode: spectator pawn, debug HUD, auto-spawns the Director if the level has none. */
UCLASS()
class AIWORLD_API AAIWorldGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	AAIWorldGameMode();
	virtual void StartPlay() override;
};
