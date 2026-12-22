using UnrealBuildTool;

public class AIWorld : ModuleRules
{
	public AIWorld(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PublicDependencyModuleNames.AddRange(new string[]
		{
			"Core", "CoreUObject", "Engine", "InputCore",
			"HTTP", "Json", "JsonUtilities", "WebSockets"
		});
	}
}
