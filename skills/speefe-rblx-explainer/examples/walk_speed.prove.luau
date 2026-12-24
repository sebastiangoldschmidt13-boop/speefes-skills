-- Measures two runs over 48 studs in play mode: one walks, one jumps all the way. Same start, same speed.
local Players = game:GetService("Players")
local function run(z: number, hop: boolean): number
	local m = Players:CreateHumanoidModelFromDescription(Instance.new("HumanoidDescription"), Enum.HumanoidRigType.R6)
	m.Parent = workspace
	m:PivotTo(CFrame.new(0, 4, z))
	local h = m:FindFirstChildOfClass("Humanoid") :: Humanoid
	local root = m:FindFirstChild("HumanoidRootPart") :: BasePart
	task.wait(1)
	local x0, t0 = root.Position.X, os.clock()
	while root.Position.X - x0 < 48 and os.clock() - t0 < 10 do
		h:Move(Vector3.xAxis)
		if hop then h.Jump = true end
		task.wait()
	end
	local t = os.clock() - t0
	m:Destroy()
	return t
end
local walk, jump = run(40, false), run(48, true)
return string.format("walk %.2f s, jump %.2f s, WalkSpeed %d", walk, jump, game:GetService("StarterPlayer").CharacterWalkSpeed)
