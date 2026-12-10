#pragma once

#include "CoreMinimal.h"
#include "AIWorldTypes.generated.h"

/** Snapshot of one resident (GET /api/world -> residents[]). */
USTRUCT(BlueprintType)
struct AIWORLD_API FAIWorldResident
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Id;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Name;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Sex;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") int32 Age = 0;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") bool bAlive = true;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString District;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Profession;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") double CashUah = 0.0;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") double WageUah = 0.0;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Lifestyle;

	/** Body values, normalised to 0..1 (values > 1.5 are assumed to be 0..100). */
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") float Health = 1.f;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") float Energy = 1.f;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") float Fitness = 0.5f;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") float Appearance = 0.5f;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") float Mood = 0.5f;

	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") TArray<FString> Diary;
	/** Last "thought" from a `reflected` event (filled client-side). */
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString LastThought;
};

/** One event from GET /api/events or the WebSocket. */
USTRUCT(BlueprintType)
struct AIWORLD_API FAIWorldEvent
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") int64 Seq = 0;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") double T = 0.0;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Date;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Kind;
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Subject;
	/** Resident id this event is about (payload.id, falls back to subject). */
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString ResidentId;
	/** Short human-readable text (thought / intent / kind). */
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString Summary;
	/** Raw payload serialised back to JSON. */
	UPROPERTY(BlueprintReadOnly, Category = "AIWorld") FString PayloadJson;
};
