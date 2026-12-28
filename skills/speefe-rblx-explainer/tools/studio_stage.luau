-- Runs inside Roblox Studio (Edit). rblx_scene.py puts a table named DATA in front of this file and says in DATA.do what to do.
-- Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
local Lighting = game:GetService("Lighting")
local Players = game:GetService("Players")

local mark = workspace:FindFirstChild("SpeefeStudWorld")
assert(mark and mark:IsA("BoolValue"), "this is not the stud world. The tool only films in its own place file")

local LIMBS = { Head = "Head", Torso = "Torso", RArm = "Right Arm", LArm = "Left Arm", RLeg = "Right Leg", LLeg = "Left Leg" }
local SIZE = { Head = Vector3.new(2, 1, 1), Torso = Vector3.new(2, 2, 1), RArm = Vector3.new(1, 2, 1), LArm = Vector3.new(1, 2, 1), RLeg = Vector3.new(1, 2, 1), LLeg = Vector3.new(1, 2, 1) }
local HIDDEN = CFrame.new(0, -4000, 0)

local function rgb(c) return Color3.fromRGB(c[1], c[2], c[3]) end

local function block(name, size, color, parent)
	local p = Instance.new("Part")
	p.Name = name
	p.Size = size
	p.Color = color
	p.Anchored = true
	p.CanCollide = false
	p.CanQuery = false
	p.TopSurface = Enum.SurfaceType.Smooth
	p.BottomSurface = Enum.SurfaceType.Smooth
	p.Material = Enum.Material.SmoothPlastic
	p.CFrame = HIDDEN
	p.Parent = parent
	return p
end

-- a person made from six plain parts, the classic look
local function noob(d, parent)
	for short in LIMBS do
		local c = if short == "Torso" then d.shirt elseif short == "RLeg" or short == "LLeg" then d.pants else d.skin
		local p = block(d.id .. "/" .. short, SIZE[short] * d.scale, rgb(c), parent)
		if short == "Head" then
			local mesh = Instance.new("SpecialMesh")
			mesh.MeshType = Enum.MeshType.Head
			mesh.Scale = Vector3.one * 1.25
			mesh.Parent = p
			local face = Instance.new("Decal")
			face.Texture = d.face or "rbxasset://textures/face.png"
			face.Face = Enum.NormalId.Front
			face.Parent = p
		end
	end
end

-- the look of a real Roblox account: clothes and hats ride on the body part they belong to
local function avatar(d, parent)
	local id = tonumber(d.user) or Players:GetUserIdFromNameAsync(d.user)
	local model = Players:CreateHumanoidModelFromDescription(Players:GetHumanoidDescriptionFromUserId(id), Enum.HumanoidRigType.R6)
	model.Name = d.id
	model:PivotTo(CFrame.new(0, 500, 0))
	model.Parent = parent
	task.wait()
	local limb = {}
	for short, long in LIMBS do
		local p = model:FindFirstChild(long)
		assert(p, "the avatar has no " .. long)
		limb[short] = p
	end
	for _, p in model:GetDescendants() do
		if p:IsA("BasePart") then
			local near, best = "Torso", math.huge
			for short, l in limb do
				local dist = (l.Position - p.Position).Magnitude
				if dist < best then near, best = short, dist end
			end
			if p:FindFirstAncestorOfClass("Accessory") then
				local w = p:FindFirstChildWhichIsA("Weld") or p:FindFirstChildWhichIsA("WeldConstraint")
				for short, l in limb do if w and (w.Part0 == l or w.Part1 == l) then near = short end end
			end
			p:SetAttribute("Limb", near)
			p:SetAttribute("Offset", limb[near].CFrame:ToObjectSpace(p.CFrame))
			p.Anchored = true
			p.CanCollide = false
			if p.Name == "HumanoidRootPart" then p.Transparency = 1 end
		end
	end
	for _, j in model:GetDescendants() do if j:IsA("JointInstance") or j:IsA("WeldConstraint") then j:Destroy() end end
	local h = model:FindFirstChildOfClass("Humanoid")
	if h then h.DisplayDistanceType = Enum.HumanoidDisplayDistanceType.None end
end

-- the real avatar, R15, with its joints: Roblox's own animations and our gestures move it. Every track stands still, frame() sets the time
local ANIM = { RightShoulder = "RightUpperArm", LeftShoulder = "LeftUpperArm", RightElbow = "RightLowerArm", LeftElbow = "LeftLowerArm", Neck = "Head", Waist = "UpperTorso" }
local UP = { RightUpperArm = "UpperTorso", LeftUpperArm = "UpperTorso", RightLowerArm = "RightUpperArm", LeftLowerArm = "LeftUpperArm", Head = "UpperTorso", UpperTorso = "LowerTorso", LowerTorso = "HumanoidRootPart" }
local function gesture(d)
	local ks = Instance.new("KeyframeSequence")
	ks.Loop = d.loop
	for _, q in d.keys do
		local k = Instance.new("Keyframe")
		k.Time = q.t
		local made = {}
		local function pose(n)
			if made[n] then return made[n] end
			local p = Instance.new("Pose")
			p.Name = n
			p.Weight = 0
			made[n] = p
			if UP[n] then pose(UP[n]):AddSubPose(p) else k:AddPose(p) end
			return p
		end
		for joint, a in q.at do
			local p = pose(ANIM[joint])
			p.CFrame = CFrame.Angles(a[1], a[2], a[3])
			p.Weight = 1
			p.EasingStyle = Enum.PoseEasingStyle.Cubic
			p.EasingDirection = Enum.PoseEasingDirection.InOut
		end
		k.Parent = ks
	end
	return game:GetService("KeyframeSequenceProvider"):RegisterKeyframeSequence(ks)
end
local function real(d, parent)
	local id = tonumber(d.user) or Players:GetUserIdFromNameAsync(d.user)
	local m = Players:CreateHumanoidModelFromDescription(Players:GetHumanoidDescriptionFromUserId(id), Enum.HumanoidRigType.R15)
	m.Name = d.id
	m:SetAttribute("Real", true)
	local h, root = m:FindFirstChildOfClass("Humanoid"), m:FindFirstChild("HumanoidRootPart")
	h.DisplayDistanceType = Enum.HumanoidDisplayDistanceType.None
	root.Anchored = true
	m.Parent = parent
	if d.scale ~= 1 then m:ScaleTo(d.scale) end
	m:SetAttribute("Hip", h.HipHeight + root.Size.Y / 2)
	m:PivotTo(HIDDEN)
	local an = h:FindFirstChildOfClass("Animator") or Instance.new("Animator", h)
	local pack = m:FindFirstChild("Animate")
	local all = {}
	for _, q in d.tracks do
		local a = Instance.new("Animation")
		a.Name = q.name
		local own = q.own and pack and pack:FindFirstChild(q.name)
		own = own and own:FindFirstChildWhichIsA("Animation")
		a.AnimationId = if q.keys then gesture(q) elseif own then own.AnimationId else "rbxassetid://" .. q.id
		local t = an:LoadAnimation(a)
		table.insert(all, t)
		t.Priority = if q.top then Enum.AnimationPriority.Action4 else Enum.AnimationPriority.Action
		t.Looped = true -- frame() decides, an ended track would be gone
		a:SetAttribute("Once", not q.loop)
		t:Play(0, 0.0001, 0)
	end
	local n = 0
	for _, t in all do -- they arrive from Roblox, the first time slowly
		while t.Length == 0 and n < 500 do
			task.wait(0.05)
			n += 1
		end
		assert(t.Length > 0, "the animation " .. t.Animation.Name .. " does not load")
	end
end
local function act(m, q)
	local c = q.root
	m:PivotTo(CFrame.new(c[1], c[2], c[3], c[4], c[5], c[6], c[7], c[8], c[9], c[10], c[11], c[12]) * CFrame.new(0, m:GetAttribute("Hip"), 0))
	local an = m:FindFirstChildOfClass("Humanoid"):FindFirstChildOfClass("Animator")
	local want = {}
	for _, x in q.mix do want[x[1]] = x end
	for _, t in an:GetPlayingAnimationTracks() do
		local x = want[t.Animation.Name]
		t:AdjustWeight(if x then math.max(x[3], 0.0001) else 0.0001, 0)
		if x then t.TimePosition = if t.Animation:GetAttribute("Once") then math.min(x[2], t.Length * 0.97) else x[2] % t.Length end
	end
	an:StepAnimations(0)
end
-- sparks and smoke of an avatar run on by themselves: let them run for one film frame, then hold them while the strips are taken
local function glow(models)
	local all = {}
	for _, m in models do
		for _, e in m:GetDescendants() do
			if e:IsA("ParticleEmitter") or e:IsA("Fire") or e:IsA("Smoke") or e:IsA("Sparkles") then table.insert(all, e) end
		end
	end
	if #all == 0 then return end
	for _, e in all do e.TimeScale = 1 end
	task.wait(1 / 30)
	for _, e in all do e.TimeScale = 0 end
end

local function prop(d, parent)
	local p = block(d.id, Vector3.new(d.size[1], d.size[2], d.size[3]), rgb(d.col), parent)
	p.Material = Enum.Material[d.mat]
	p:SetAttribute("Alpha", d.alpha)
	if d.shape == "Ball" then p.Shape = Enum.PartType.Ball
	elseif d.shape == "Cylinder" or d.shape == "Coin" then p.Shape = Enum.PartType.Cylinder
	elseif d.shape == "Wedge" then p.Shape = Enum.PartType.Wedge end
	if d.shape == "Text" then
		p:SetAttribute("Alpha", 1)
		p.CastShadow = false
		local gui = Instance.new("SurfaceGui")
		gui.Face = Enum.NormalId.Back
		gui.SizingMode = Enum.SurfaceGuiSizingMode.PixelsPerStud
		gui.PixelsPerStud = 60
		gui.LightInfluence = 0
		gui.Parent = p
		local t = Instance.new("TextLabel")
		t.Size = UDim2.fromScale(1, 1)
		t.BackgroundTransparency = 1
		t.TextScaled = true
		t.Text = d.text
		t.FontFace = Font.new("rbxasset://fonts/families/" .. (d.font or "FredokaOne") .. ".json")
		t.TextColor3 = rgb(d.col)
		t.Parent = gui
		local line = Instance.new("UIStroke")
		line.Thickness = 9
		line.LineJoinMode = Enum.LineJoinMode.Round
		line.Color = Color3.fromRGB(16, 18, 26)
		if d.col[1] + d.col[2] + d.col[3] > 260 then line.Parent = t end -- dark letters stand on something bright: no dark rim
	end
end

-- the light of a plan's "mood". day is not in the list: it leaves the place as it is
local MOODS = {
	vivid = { time = "13:20:00", ambient = { 138, 138, 160 }, outdoor = { 168, 170, 196 }, light = 2.5, tint = { 255, 252, 248 }, bright = 0.01, contrast = 0.14, saturation = 0.34, bloom = { 0.3, 24, 1.9 }, air = { 0.26, { 196, 224, 255 }, { 150, 190, 255 }, 1.1, 0 } },
	sunset = { time = "17:40:00", ambient = { 95, 65, 75 }, outdoor = { 175, 115, 95 }, light = 2.2, tint = { 255, 216, 184 }, bright = 0, contrast = 0.08, saturation = 0.15, bloom = { 0.5, 24, 1.6 }, air = { 0.3, { 255, 180, 130 }, { 180, 90, 80 }, 1.5, 0.4 } },
	night = { time = "00:00:00", ambient = { 55, 62, 100 }, outdoor = { 90, 100, 160 }, light = 1.5, tint = { 180, 192, 255 }, bright = 0, contrast = 0.1, saturation = -0.1, bloom = { 0.9, 32, 1.1 }, air = { 0.3, { 40, 50, 90 }, { 20, 22, 50 }, 1, 0 } },
	studio = { time = "14:00:00", ambient = { 150, 150, 156 }, outdoor = { 172, 172, 178 }, light = 2, tint = { 255, 255, 255 }, bright = 0.03, contrast = 0.02, saturation = 0.05, bloom = { 0.25, 24, 2 }, air = { 0.35, { 228, 234, 244 }, { 228, 234, 244 }, 2.5, 0 } },
	storm = { time = "12:00:00", ambient = { 72, 78, 90 }, outdoor = { 100, 108, 122 }, light = 0.9, tint = { 190, 200, 215 }, bright = -0.05, contrast = 0.12, saturation = -0.35, bloom = { 0.2, 16, 2 }, air = { 0.45, { 110, 118, 132 }, { 60, 66, 80 }, 2.5, 0 } },
	arcade = { time = "20:30:00", ambient = { 100, 60, 140 }, outdoor = { 125, 80, 185 }, light = 1.6, tint = { 245, 222, 255 }, bright = 0, contrast = 0.12, saturation = 0.4, bloom = { 1.2, 28, 0.95 }, air = { 0.25, { 120, 60, 190 }, { 40, 20, 80 }, 1, 0 } },
}
local KEEP = { "Ambient", "OutdoorAmbient", "Brightness", "TimeOfDay", "GeographicLatitude" }

local function unmood()
	for _, x in Lighting:GetChildren() do
		if x.Name ~= "SpeefeMoodPark" and string.sub(x.Name, 1, 10) == "SpeefeMood" then x:Destroy() end
	end
	local park = Lighting:FindFirstChild("SpeefeMoodPark")
	if park then
		for _, x in park:GetChildren() do x.Parent = Lighting end
		park:Destroy()
	end
	for _, k in KEEP do
		local v = Lighting:GetAttribute("SpeefeMood" .. k)
		if v ~= nil then
			Lighting[k] = v
			Lighting:SetAttribute("SpeefeMood" .. k, nil)
		end
	end
end

local function mood(m)
	for _, k in KEEP do Lighting:SetAttribute("SpeefeMood" .. k, Lighting[k]) end
	Lighting.Ambient = rgb(m.ambient)
	Lighting.OutdoorAmbient = rgb(m.outdoor)
	Lighting.Brightness = m.light
	-- only one Atmosphere works: the place's own waits in a folder until clear
	local park = Instance.new("Folder")
	park.Name = "SpeefeMoodPark"
	park.Parent = Lighting
	for _, x in Lighting:GetChildren() do if x:IsA("Atmosphere") then x.Parent = park end end
	local function add(kind, props)
		local x = Instance.new(kind)
		x.Name = "SpeefeMood" .. kind
		for k, v in props do x[k] = v end
		x.Parent = Lighting
	end
	add("ColorCorrectionEffect", { TintColor = rgb(m.tint), Brightness = m.bright, Contrast = m.contrast, Saturation = m.saturation })
	add("BloomEffect", { Intensity = m.bloom[1], Size = m.bloom[2], Threshold = m.bloom[3] })
	add("Atmosphere", { Density = m.air[1], Color = rgb(m.air[2]), Decay = rgb(m.air[3]), Haze = m.air[4], Glare = m.air[5] })
end

-- a plan's "floor": the plate of the map in another colour, and back
local function floor(col)
	local maps = workspace:FindFirstChild("Maps")
	for _, p in maps and maps:GetDescendants() or {} do
		if p:IsA("BasePart") and p.Name == "Baseplate" then
			local was = p:GetAttribute("SpeefeFloor")
			if was then
				p.Color = was
				p:SetAttribute("SpeefeFloor", nil)
			end
			if col and p:IsDescendantOf(maps:FindFirstChild(DATA.map)) then
				p:SetAttribute("SpeefeFloor", p.Color)
				p.Color = rgb(col)
			end
		end
	end
end

local function clear()
	floor(nil)
	local old = workspace:FindFirstChild("SpeefeStage")
	if old then old:Destroy() end
	unmood()
end

local function build()
	clear()
	local stage = Instance.new("Folder")
	stage.Name = "SpeefeStage"
	stage.Parent = workspace
	for _, d in DATA.people do
		if d.tracks then real(d, stage) elseif d.user then avatar(d, stage) else noob(d, stage) end
	end
	for _, d in DATA.props do prop(d, stage) end
	local time = DATA.time
	if DATA.mood then
		local m = assert(MOODS[DATA.mood], "there is no mood " .. DATA.mood)
		mood(m) -- keeps what was there before the time below is set
		if not DATA.own then time = m.time end -- the plan's own "time" wins
	end
	if DATA.floor then floor(DATA.floor) end
	Lighting.TimeOfDay = time
	if DATA.sun then -- which side the sun stands on
		if Lighting:GetAttribute("SpeefeMoodGeographicLatitude") == nil then Lighting:SetAttribute("SpeefeMoodGeographicLatitude", Lighting.GeographicLatitude) end
		Lighting.GeographicLatitude = if DATA.sun == "front" then -math.abs(Lighting.GeographicLatitude) else math.abs(Lighting.GeographicLatitude)
	end
	local maps = workspace:FindFirstChild("Maps")
	assert(maps and maps:FindFirstChild(DATA.map), "the place has no map " .. DATA.map)
	game:GetService("Selection"):Set({})
	local v = workspace.CurrentCamera.ViewportSize
	return string.format("%d %d", v.X, v.Y)
end

local function camera()
	local c, k = workspace.CurrentCamera, DATA.cam
	c.CameraType = Enum.CameraType.Scriptable
	c.FieldOfView = DATA.fov
	c.CFrame = CFrame.new(k[1], k[2], k[3], k[4], k[5], k[6], k[7], k[8], k[9], k[10], k[11], k[12])
	c.Focus = c.CFrame * CFrame.new(0, 0, -20) -- Studio (December 2026) turns its edit camera to the focus point
	return "ok"
end

local function frame()
	local stage = workspace:FindFirstChild("SpeefeStage")
	assert(stage, "the stage is not built")
	local limbs = {}
	for name, q in DATA.at do
		local p = stage:FindFirstChild(name)
		local cf = if q[1] then CFrame.new(q[1], q[2], q[3], q[4], q[5], q[6], q[7], q[8], q[9], q[10], q[11], q[12]) else HIDDEN
		if p then
			p.CFrame = cf
			if q[13] then
				p.Size = Vector3.new(math.max(0.05, q[13]), math.max(0.05, q[14]), math.max(0.05, q[15]))
				p.Transparency = math.max(q[16], p:GetAttribute("Alpha") or 0)
			end
		else
			limbs[name] = cf
		end
	end
	local live = {}
	for name, q in DATA.real or {} do
		local m = stage:FindFirstChild(name)
		act(m, q)
		table.insert(live, m)
	end
	glow(live)
	for _, model in stage:GetChildren() do
		if model:IsA("Model") and not model:GetAttribute("Real") then
			for _, p in model:GetDescendants() do
				local near = p:GetAttribute("Limb")
				local cf = near and limbs[model.Name .. "/" .. near]
				if cf then p.CFrame = cf * p:GetAttribute("Offset") end
			end
		end
	end
	return camera()
end

if DATA["do"] == "build" then return build() end
if DATA["do"] == "frame" then return frame() end
if DATA["do"] == "camera" then return camera() end
if DATA["do"] == "clear" then
	clear()
	workspace.CurrentCamera.CameraType = Enum.CameraType.Fixed
	return "cleared"
end
error("DATA.do is not known")
