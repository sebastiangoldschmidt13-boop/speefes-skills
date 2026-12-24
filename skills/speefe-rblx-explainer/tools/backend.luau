--!strict
-- The game behind the stud world. Parts say what they do with a tag, so a new part works as soon as it has one.
-- Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
local CollectionService = game:GetService("CollectionService")
local Players = game:GetService("Players")
local RunService = game:GetService("RunService")
local TweenService = game:GetService("TweenService")

local START_CASH = 500 -- enough to show a purchase on camera
local lastTouch: { [Player]: { [Instance]: number } } = {}
local stageOf: { [Player]: BasePart } = {}
local banked = 0 -- what the collector holds until someone steps on the cash pad

local function value(part: Instance, name: string, default: number): number
	local v = part:FindFirstChild(name)
	return if v and v:IsA("NumberValue") then v.Value else default
end

local function playerOf(hit: BasePart): (Player?, Humanoid?)
	local model = hit:FindFirstAncestorOfClass("Model")
	local humanoid = model and model:FindFirstChildOfClass("Humanoid")
	return model and Players:GetPlayerFromCharacter(model), humanoid
end

local function stat(player: Player, name: string): IntValue?
	local stats = player:FindFirstChild("leaderstats")
	local v = stats and stats:FindFirstChild(name)
	return if v and v:IsA("IntValue") then v else nil
end

-- true at most once per `wait` seconds for a player and a part: Touched fires many times for one step
local function once(player: Player, part: Instance, wait: number): boolean
	local seen = lastTouch[player]
	if not seen then return false end
	local now = os.clock()
	if now - (seen[part] or -math.huge) < wait then return false end
	seen[part] = now
	return true
end

local function setOn(dropper: Instance, on: boolean)
	local v = dropper:FindFirstChild("On")
	if v and v:IsA("NumberValue") then v.Value = if on then 1 else 0 end
end

local function plain(name: string, size: Vector3, color: Color3, at: CFrame): Part
	local p = Instance.new("Part")
	p.Name = name
	p.Size = size
	p.Color = color
	p.CFrame = at
	p.Anchored = true
	p.CanCollide = false
	p.Material = Enum.Material.SmoothPlastic
	return p
end

local pets: { [Player]: { Part } } = {}
local towers: { [Instance]: { at: Vector3, head: Part, ready: number } } = {}

local actions: { [string]: (part: BasePart, player: Player, humanoid: Humanoid) -> () } = {
	Kill = function(_, _, humanoid) humanoid.Health = 0 end,
	Checkpoint = function(part, player)
		local stage = stat(player, "Stage")
		local n = value(part, "Stage", 0)
		if stage and n > stage.Value then
			stage.Value = n
			stageOf[player] = part
		end
	end,
	Coin = function(part, player)
		if part.Transparency > 0 then return end
		local cash = stat(player, "Cash")
		if cash then cash.Value += value(part, "Value", 1) end
		part.Transparency = 1
		task.delay(5, function() part.Transparency = 0 end)
	end,
	CashPad = function(_, player)
		local cash = stat(player, "Cash")
		if cash and banked > 0 then
			cash.Value += banked
			banked = 0
		end
	end,
	Button = function(part, player)
		local cash = stat(player, "Cash")
		local price = value(part, "Price", 0)
		if not cash or part.Transparency > 0 or cash.Value < price or not once(player, part, 1) then return end
		cash.Value -= price
		part.Transparency = 0.8
		for _, d in CollectionService:GetTagged("Dropper") do
			if value(d, "On", 0) == 0 then setOn(d, true) break end
		end
	end,
	Win = function(part, player)
		local cash = stat(player, "Cash")
		if cash and once(player, part, 10) then cash.Value += value(part, "Prize", 1000) end
	end,
	-- an egg takes its price and gives a small pet in its own colour that floats behind the player, three at most
	Egg = function(part, player, humanoid)
		local cash, root = stat(player, "Cash"), humanoid.RootPart
		local mine = pets[player]
		if not (cash and root and mine) or #mine >= 3 or cash.Value < value(part, "Price", 0) or not once(player, part, 1.5) then return end
		cash.Value -= value(part, "Price", 0)
		TweenService:Create(part, TweenInfo.new(0.09, Enum.EasingStyle.Sine, Enum.EasingDirection.InOut, 5, true), { CFrame = part.CFrame * CFrame.Angles(0, 0, 0.25) }):Play()
		local pet = plain("Pet", Vector3.new(1.8, 1.8, 1.8), part.Color, root.CFrame)
		pet.Shape = Enum.PartType.Ball
		local worth = Instance.new("NumberValue")
		worth.Name = "Worth"
		worth.Value = value(part, "Price", 0) * 2
		worth.Parent = pet
		pet.Parent = workspace
		table.insert(mine, pet)
	end,
	Sell = function(part, player)
		local cash, mine = stat(player, "Cash"), pets[player]
		if not (cash and mine) or #mine == 0 or not once(player, part, 1) then return end
		for _, pet in mine do
			cash.Value += value(pet, "Worth", 0)
			pet:Destroy()
		end
		table.clear(mine)
	end,
	TowerPad = function(part, player)
		local cash = stat(player, "Cash")
		if towers[part] or not cash or cash.Value < value(part, "Price", 0) or not once(player, part, 1) then return end
		cash.Value -= value(part, "Price", 0)
		local top = part.CFrame * CFrame.new(0, part.Size.Y / 2, 0)
		local foot = plain("Tower", Vector3.new(5, 9, 5), Color3.fromRGB(163, 162, 165), top * CFrame.new(0, 4.5, 0))
		local head = plain("TowerHead", Vector3.new(6, 3, 6), Color3.fromRGB(196, 40, 28), top * CFrame.new(0, 10.5, 0))
		foot.Parent = workspace
		head.Parent = workspace
		towers[part] = { at = head.Position, head = head, ready = 0 }
	end,
	Gate = function(part, player)
		local cash = stat(player, "Cash")
		if cash and cash.Value >= value(part, "Price", 0) and once(player, part, 2) then
			part.CanCollide = false
			TweenService:Create(part, TweenInfo.new(0.4), { Transparency = 1 }):Play()
			task.delay(4, function() part.CanCollide = true part.Transparency = 0.45 end)
		end
	end,
}

for tag, act in actions do
	local function bind(part: Instance)
		if not part:IsA("BasePart") then return end
		part.Touched:Connect(function(hit)
			local player, humanoid = playerOf(hit)
			if player and humanoid and humanoid.Health > 0 then act(part, player, humanoid) end
		end)
	end
	for _, part in CollectionService:GetTagged(tag) do bind(part) end
	CollectionService:GetInstanceAddedSignal(tag):Connect(bind)
end

for _, belt in CollectionService:GetTagged("Belt") do
	if belt:IsA("BasePart") then belt.AssemblyLinearVelocity = belt.CFrame.LookVector * -value(belt, "Speed", 10) end
end

for _, collector in CollectionService:GetTagged("Collector") do
	if collector:IsA("BasePart") then
		collector.Touched:Connect(function(hit)
			local worth = hit:FindFirstChild("Worth")
			if worth and worth:IsA("NumberValue") then
				banked += worth.Value
				hit:Destroy()
			end
		end)
	end
end

local due: { [Instance]: number } = {}
RunService.Heartbeat:Connect(function()
	local now = os.clock()
	for _, dropper in CollectionService:GetTagged("Dropper") do
		if dropper:IsA("BasePart") and value(dropper, "On", 0) == 1 and now >= (due[dropper] or 0) then
			due[dropper] = now + value(dropper, "Every", 1.5)
			local ore = Instance.new("Part")
			ore.Name = "Ore"
			ore.Size = Vector3.new(1.6, 1.6, 1.6)
			ore.Color = dropper.Color
			ore.CFrame = dropper.CFrame * CFrame.new(3, -2.6, 0)
			local worth = Instance.new("NumberValue")
			worth.Name = "Worth"
			worth.Value = value(dropper, "Value", 5)
			worth.Parent = ore
			ore.Parent = workspace
			game:GetService("Debris"):AddItem(ore, 25)
		end
	end
end)

-- pets float after their player
RunService.Heartbeat:Connect(function(dt)
	for player, mine in pets do
		local root = player.Character and player.Character:FindFirstChild("HumanoidRootPart")
		if root and root:IsA("BasePart") then
			for i, pet in mine do
				local goal = root.CFrame * CFrame.new((i - 2) * 2.6, 0.6 + math.sin(os.clock() * 4 + i) * 0.35, 4.5)
				pet.CFrame = pet.CFrame:Lerp(goal, math.min(1, dt * 8))
			end
		end
	end
end)

-- workspace attribute Wave = number of enemies: they walk along the Waypoint parts in their order, towers shoot them
local REACH, SPEED = 26, 10
local walkers: { { part: Part, step: number, life: number } } = {}
workspace:GetAttributeChangedSignal("Wave"):Connect(function()
	local count = workspace:GetAttribute("Wave")
	local path = CollectionService:GetTagged("Waypoint")
	if type(count) ~= "number" or count < 1 or #path < 2 then return end
	table.sort(path, function(a, b) return value(a, "Order", 0) < value(b, "Order", 0) end)
	for i = 1, math.min(count, 40) do
		task.delay((i - 1) * 0.7, function()
			local first = path[1] :: BasePart
			local p = plain("Enemy", Vector3.new(2.5, 4, 2.5), Color3.fromRGB(75, 151, 75), first.CFrame * CFrame.new(0, 2.2, 0))
			p.Parent = workspace
			table.insert(walkers, { part = p, step = 2, life = 3 })
		end)
	end
end)
RunService.Heartbeat:Connect(function(dt)
	if #walkers == 0 then return end
	local path = CollectionService:GetTagged("Waypoint")
	table.sort(path, function(a, b) return value(a, "Order", 0) < value(b, "Order", 0) end)
	for i = #walkers, 1, -1 do
		local w = walkers[i]
		local goal = path[w.step]
		if w.life <= 0 or not goal then
			w.part:Destroy()
			table.remove(walkers, i)
		elseif goal:IsA("BasePart") then
			local to = goal.Position + Vector3.new(0, 2.2, 0) - w.part.Position
			local way = SPEED * dt
			if to.Magnitude <= way then w.step += 1 else w.part.CFrame += to.Unit * way end
		end
	end
	for _, tower in towers do
		if os.clock() >= tower.ready then
			for _, w in walkers do
				local gap = w.part.Position - tower.at
				if gap.Magnitude <= REACH then
					tower.ready = os.clock() + 0.6
					w.life -= 1
					local beam = plain("Shot", Vector3.new(0.3, 0.3, gap.Magnitude), Color3.fromRGB(245, 205, 48), CFrame.lookAt(tower.at + gap / 2, w.part.Position))
					beam.Material = Enum.Material.Neon
					beam.Parent = workspace
					task.delay(0.1, function() beam:Destroy() end)
					break
				end
			end
		end
	end
end)

-- workspace attribute Disaster = true: everything tagged Break comes loose, from the top down
workspace:GetAttributeChangedSignal("Disaster"):Connect(function()
	if workspace:GetAttribute("Disaster") ~= true then return end
	local parts = CollectionService:GetTagged("Break")
	table.sort(parts, function(a, b) return (a :: BasePart).Position.Y > (b :: BasePart).Position.Y end)
	for i, part in parts do
		if part:IsA("BasePart") then
			task.delay(i * 0.04, function()
				part.Anchored = false
				part:ApplyImpulse(Vector3.new(math.random(-50, 50), math.random(10, 35), math.random(-50, 50)) * part.AssemblyMass)
			end)
		end
	end
end)

local function join(player: Player)
	lastTouch[player] = {}
	pets[player] = {}
	local stats = Instance.new("Folder")
	stats.Name = "leaderstats"
	for name, start in { Cash = START_CASH, Stage = 0 } do
		local v = Instance.new("IntValue")
		v.Name = name
		v.Value = start
		v.Parent = stats
	end
	stats.Parent = player
	player.CharacterAdded:Connect(function(character)
		local stage = stageOf[player]
		if stage then
			task.wait()
			character:PivotTo(stage.CFrame + Vector3.new(0, stage.Size.Y / 2 + 3, 0))
		end
	end)
end

for _, player in Players:GetPlayers() do task.spawn(join, player) end
Players.PlayerAdded:Connect(join)
Players.PlayerRemoving:Connect(function(player)
	lastTouch[player] = nil
	for _, pet in pets[player] or {} do pet:Destroy() end
	pets[player] = nil
	stageOf[player] = nil
end)
