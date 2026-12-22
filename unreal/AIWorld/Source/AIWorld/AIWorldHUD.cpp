#include "AIWorldHUD.h"
#include "AIWorldSubsystem.h"

#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Engine/Font.h"
#include "Engine/World.h"
#include "Engine/GameInstance.h"
#include "GameFramework/PlayerController.h"
#include "InputCoreTypes.h"

UAIWorldSubsystem* AAIWorldHUD::GetAIWorld() const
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

void AAIWorldHUD::PollKeys(UAIWorldSubsystem* Sub)
{
	if (!PlayerOwner || !Sub)
	{
		return;
	}
	if (PlayerOwner->WasInputKeyJustPressed(EKeys::One))
	{
		Sub->RunDays(1);
	}
	if (PlayerOwner->WasInputKeyJustPressed(EKeys::Two))
	{
		Sub->RunDays(7);
	}
	if (PlayerOwner->WasInputKeyJustPressed(EKeys::Three))
	{
		Sub->RunMonths(1);
	}
	if (PlayerOwner->WasInputKeyJustPressed(EKeys::R))
	{
		Sub->RefreshWorld();
	}
}

void AAIWorldHUD::DrawHUD()
{
	Super::DrawHUD();

	UAIWorldSubsystem* Sub = GetAIWorld();
	if (!Canvas || !Sub || !GEngine)
	{
		return;
	}
	PollKeys(Sub);

	UFont* Font = GEngine->GetMediumFont();
	const float X = 20.f;
	float Y = 20.f;
	const float Line = 20.f;

	DrawRect(FLinearColor(0.f, 0.f, 0.f, 0.55f), 10.f, 10.f, 760.f, 330.f);

	DrawText(FString::Printf(TEXT("AI World   date: %s"), Sub->bWorldLoaded ? *Sub->Date : TEXT("(no data)")),
		FLinearColor::White, X, Y, Font, 1.3f);
	Y += Line * 1.5f;

	DrawText(FString::Printf(TEXT("Server: %s   WS: %s   Residents: %d   %s"),
			*Sub->ServerUrl,
			Sub->bWebSocketConnected ? TEXT("connected") : TEXT("offline"),
			Sub->Residents.Num(),
			Sub->bRunning ? TEXT("[RUNNING]") : TEXT("")),
		Sub->bWorldLoaded ? FLinearColor::Green : FLinearColor::Red, X, Y, Font, 1.0f);
	Y += Line;

	DrawText(TEXT("Keys: 1 = +1 day, 2 = +1 week, 3 = +1 month, R = refresh, WASD + mouse = fly"),
		FLinearColor(0.8f, 0.8f, 0.8f), X, Y, Font, 1.0f);
	Y += Line;

	if (!Sub->LastError.IsEmpty())
	{
		DrawText(Sub->LastError, FLinearColor(1.f, 0.4f, 0.3f), X, Y, Font, 1.0f);
		Y += Line;
	}

	Y += 6.f;
	for (const FString& L : Sub->RecentLog)
	{
		DrawText(L.Left(110), FLinearColor(1.f, 0.9f, 0.5f), X, Y, Font, 0.9f);
		Y += Line * 0.9f;
	}
}
