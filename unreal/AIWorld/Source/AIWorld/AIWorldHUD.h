#pragma once

#include "CoreMinimal.h"
#include "GameFramework/HUD.h"
#include "AIWorldHUD.generated.h"

class UAIWorldSubsystem;

/** Debug HUD: date, status, last events. Keys: 1 = +1 day, 2 = +1 week, 3 = +1 month, R = refresh. */
UCLASS()
class AIWORLD_API AAIWorldHUD : public AHUD
{
	GENERATED_BODY()

public:
	virtual void DrawHUD() override;

private:
	UAIWorldSubsystem* GetAIWorld() const;
	void PollKeys(UAIWorldSubsystem* Sub);
};
