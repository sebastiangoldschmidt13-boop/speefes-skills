-- Walks against jumps over 48 studs on different grounds, in play mode. Same start, same speed. Returns JSON: time and the path every 0.1 s.
local Players = game:GetService("Players")
local Http = game:GetService("HttpService")
local LONG = 48
local function part(size: Vector3, cf: CFrame, mat: Enum.Material?, class: string?): BasePart
	local p = Instance.new(class or "Part") :: BasePart
	p.Anchored = true; p.Size = size; p.CFrame = cf; p.Material = mat or Enum.Material.Plastic; p.Parent = workspace
	return p
end
local H = 60 -- every course hangs in the air, away from the world
local COURSES: { [string]: (number) -> () } = {
	flat = function(z) part(Vector3.new(90, 2, 8), CFrame.new(24, H - 1, z)) end,
	ice = function(z) part(Vector3.new(90, 2, 8), CFrame.new(24, H - 1, z), Enum.Material.Ice) end,
	ramp = function(z)
		part(Vector3.new(20, 2, 8), CFrame.new(-10, H - 1, z)); part(Vector3.new(20, 2, 8), CFrame.new(58, H + 23, z))
		local a = math.atan(24 / 48); part(Vector3.new(48 / math.cos(a), 2, 8), CFrame.new(24, H + 12, z) * CFrame.Angles(0, 0, a) * CFrame.new(0, -1, 0))
	end,
	stairs = function(z)
		part(Vector3.new(20, 2, 8), CFrame.new(-10, H - 1, z)); part(Vector3.new(20, 2, 8), CFrame.new(58, H + 23, z))
		for i = 1, 24 do part(Vector3.new(2, i, 8), CFrame.new(i * 2 - 1, H + i / 2, z)) end
	end,
	blocks = function(z)
		part(Vector3.new(20, 2, 8), CFrame.new(-10, H - 1, z)); part(Vector3.new(20, 2, 8), CFrame.new(58, H + 23, z))
		for i = 1, 6 do part(Vector3.new(8, i * 4, 8), CFrame.new(i * 8 - 4, H + i * 2, z)) end
	end,
	water = function(z)
		part(Vector3.new(20, 2, 8), CFrame.new(-10, H - 1, z)); part(Vector3.new(24, 2, 8), CFrame.new(60, H - 1, z)); part(Vector3.new(52, 2, 12), CFrame.new(24, H - 13, z))
		workspace.Terrain:FillBlock(CFrame.new(24, H - 6, z), Vector3.new(48, 12, 12), Enum.Material.Water)
	end,
}
local function run(course: string, hop: boolean, z: number)
	COURSES[course](z)
	local m = Players:CreateHumanoidModelFromDescription(Instance.new("HumanoidDescription"), Enum.HumanoidRigType.R15)
	m.Parent = workspace; m:PivotTo(CFrame.new(-6, H + 4, z))
	local h = m:FindFirstChildOfClass("Humanoid") :: Humanoid
	local root = m:FindFirstChild("HumanoidRootPart") :: BasePart
	task.wait(1.2)
	local ground = root.Position.Y
	while root.Position.X < 0 do h:Move(Vector3.xAxis); task.wait() end
	local t0, nxt, path = os.clock(), 0, {}
	while root.Position.X < LONG and os.clock() - t0 < 9 do
		local t = os.clock() - t0
		if t >= nxt then table.insert(path, { math.round(root.Position.X * 100) / 100, math.round((root.Position.Y - ground) * 100) / 100 }); nxt += 0.1 end
		h:Move(Vector3.xAxis)
		if hop then h.Jump = true end
		task.wait()
	end
	local t = os.clock() - t0
	local out = { course = course, hop = hop, time = math.round(t * 100) / 100, there = root.Position.X >= LONG, x = math.round(root.Position.X * 10) / 10, path = path }
	m:Destroy()
	return out
end
workspace:SetAttribute("Proof", nil)
task.spawn(function()
	local R, left, z = {}, 0, 200
	for _, c in { "flat", "ice", "ramp", "stairs", "blocks", "water" } do
		for _, hop in { false, true } do
			for turn = 1, 2 do
				z += 20; left += 1
				local zz = z
				task.spawn(function()
					local ok, r = pcall(run, c, hop, zz)
					table.insert(R, if ok then r else { course = c, hop = hop, error = tostring(r) }); left -= 1
				end)
				task.wait(0.1)
			end
		end
	end
	local t = os.clock()
	while left > 0 and os.clock() - t < 60 do task.wait(0.1) end
	workspace:SetAttribute("Proof", Http:JSONEncode(R))
end)
return "WAIT"
