using UnrealBuildTool;
using System.Collections.Generic;

public class AIWorldTarget : TargetRules
{
	public AIWorldTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.V4;
		IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_3;
		ExtraModuleNames.Add("AIWorld");
	}
}
