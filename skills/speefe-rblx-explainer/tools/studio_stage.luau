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
		line.Parent = t
	end
end

local function clear()
	local old = workspace:FindFirstChild("SpeefeStage")
	if old then old:Destroy() end
end

local function build()
	clear()
	local stage = Instance.new("Folder")
	stage.Name = "SpeefeStage"
	stage.Parent = workspace
	for _, d in DATA.people do
		if d.user then avatar(d, stage) else noob(d, stage) end
	end
	for _, d in DATA.props do prop(d, stage) end
	Lighting.TimeOfDay = DATA.time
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
	for _, model in stage:GetChildren() do
		if model:IsA("Model") then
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
