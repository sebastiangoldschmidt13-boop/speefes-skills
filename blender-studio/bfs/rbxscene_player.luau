--!nocheck
-- Fight scene player (made by bfs.rbxscene). Plays the baked Blender fight in Roblox:
-- rigs through Motor6D.Transform, camera, effects, screen flashes, speed lines and light changes.
-- Press Play in Studio, then the "Play fight" button (or key P). Skip: the Skip button or key X.
-- Everything it changes (camera, character movement, Lighting) is stored first and put back at the end,
-- on skip, on an error and if the character dies.
local model = script.Parent
local RunService = game:GetService("RunService")
local Players = game:GetService("Players")
local UIS = game:GetService("UserInputService")
local Lighting = game:GetService("Lighting")
local GuiService = game:GetService("GuiService")
local player = Players.LocalPlayer
local DATA = model:WaitForChild("Data")
local META = require(DATA:WaitForChild("Meta"))
local origin = model:WaitForChild("Origin")
local FPS, N = META.fps, META.frames

-- ------------------------------------------------------------------ decoding
local function nums(s)
	local t = {}
	for v in string.gmatch(s, "[^,]+") do
		t[#t + 1] = tonumber(v)
	end
	return t
end

local function loadTrack(prefix)
	-- modules prefix_1.. each return {start = frame, recs = "a,b,c;d,e;..."}; an empty record = hidden
	local out, i = {}, 1
	while DATA:FindFirstChild(prefix .. "_" .. i) do
		local m = require(DATA[prefix .. "_" .. i])
		local f = m.start
		for _, rec in ipairs(string.split(m.recs, ";")) do
			out[f] = (rec ~= "") and nums(rec) or false
			f += 1
		end
		i += 1
	end
	return out
end

local loaded = false
local camTrack, actorTracks, fxTracks, scrTracks, lightTrack
local function loadAll()
	if loaded then return end
	camTrack = loadTrack("Camera")
	actorTracks = {}
	for id in pairs(META.actors) do
		actorTracks[id] = loadTrack("Actor_" .. id)
	end
	fxTracks = {}
	-- fx records live in shared chunks: FX_k returns {[index] = {start, "recs"}}
	local k = 1
	while DATA:FindFirstChild("FX_" .. k) do
		for idx, v in pairs(require(DATA["FX_" .. k])) do
			local recs = {}
			for _, rec in ipairs(string.split(v[2], ";")) do
				recs[#recs + 1] = (rec ~= "") and nums(rec) or false
			end
			fxTracks[idx] = { start = v[1], recs = recs }
		end
		k += 1
	end
	scrTracks = {}
	for i, sm in ipairs(META.screen) do
		scrTracks[i] = { start = sm.start, a = nums(sm.alpha) }
	end
	lightTrack = META.light_changes -- {{frame, presetIndex}, ...}
	loaded = true
end

-- ------------------------------------------------------------------ helpers
local function q2cf(x, y, z, qx, qy, qz, qw)
	return CFrame.new(x, y, z, qx, qy, qz, qw)
end

local actors = {}
for id in pairs(META.actors) do
	local m = model.Actors:WaitForChild(id)
	local motors = {}
	for _, name in ipairs(META.joint_order) do
		local part = m:WaitForChild(META.joint_part[name])
		motors[#motors + 1] = part:WaitForChild(name)
	end
	actors[id] = { model = m, root = m:WaitForChild("HumanoidRootPart"), motors = motors }
end

-- ------------------------------------------------------------------ state store / restore
local saved, running, conn, inputConn, gui, fxPool, atmos, cc, glowPart = nil, false, nil, nil, nil, {}, nil, nil, nil
local LIGHT_PROPS = { "Ambient", "OutdoorAmbient", "Brightness", "ClockTime", "ColorShift_Top", "ExposureCompensation",
	"EnvironmentDiffuseScale", "EnvironmentSpecularScale", "FogColor", "FogEnd", "FogStart" }

local function store()
	local cam = workspace.CurrentCamera
	saved = { camType = cam.CameraType, camSubject = cam.CameraSubject, fov = cam.FieldOfView, light = {}, children = {} }
	for _, p in ipairs(LIGHT_PROPS) do
		saved.light[p] = Lighting[p]
	end
	for _, c in ipairs(Lighting:GetChildren()) do
		if c:IsA("Atmosphere") or c:IsA("PostEffect") or c:IsA("Sky") then
			saved.children[c] = c.Parent
			c.Parent = nil
		end
	end
	local ch = player.Character
	local hum = ch and ch:FindFirstChildOfClass("Humanoid")
	if hum then
		saved.hum, saved.ws, saved.jh, saved.jp = hum, hum.WalkSpeed, hum.JumpHeight, hum.JumpPower
		hum.WalkSpeed, hum.JumpHeight, hum.JumpPower = 0, 0, 0
	end
end

local function restore()
	if not saved then return end
	local cam = workspace.CurrentCamera
	pcall(function()
		cam.CameraType = saved.camType == Enum.CameraType.Scriptable and Enum.CameraType.Custom or saved.camType
		cam.CameraSubject = saved.camSubject
		cam.FieldOfView = saved.fov
	end)
	for p, v in pairs(saved.light) do
		pcall(function() Lighting[p] = v end)
	end
	if atmos then atmos:Destroy() atmos = nil end
	if cc then cc:Destroy() cc = nil end
	for c, par in pairs(saved.children) do
		pcall(function() c.Parent = par end)
	end
	if saved.hum and saved.hum.Parent then
		saved.hum.WalkSpeed, saved.hum.JumpHeight, saved.hum.JumpPower = saved.ws, saved.jh, saved.jp
	end
	saved = nil
end

-- ------------------------------------------------------------------ screen overlay
local function buildGui()
	local g = Instance.new("ScreenGui")
	g.Name = "FightPlayer"
	g.ResetOnSpawn = false
	g.IgnoreGuiInset = true
	g.ZIndexBehavior = Enum.ZIndexBehavior.Sibling
	g.DisplayOrder = 50
	local layers = {}
	for i, sm in ipairs(META.screen) do
		if sm.kind == "speedlines" then
			local holder = Instance.new("Frame")
			holder.BackgroundTransparency = 1
			holder.Size = UDim2.fromScale(1, 1)
			holder.Visible = false
			holder.ZIndex = 10 + i
			for k = 1, 56 do
				local a = (k / 56) * math.pi * 2 + (k % 3) * 0.05
				local r = 0.42 + (k % 5) * 0.03
				local line = Instance.new("Frame")
				line.AnchorPoint = Vector2.new(0.5, 0.5)
				line.BorderSizePixel = 0
				line.BackgroundColor3 = Color3.new(sm.color[1], sm.color[2], sm.color[3])
				line.Size = UDim2.new(0.75, 0, 0, 2 + (k % 4) * 2)
				line.Position = UDim2.fromScale(0.5 + math.cos(a) * r, 0.5 + math.sin(a) * r * 1.6)
				line.Rotation = math.deg(a)
				line.ZIndex = 10 + i
				line.Parent = holder
			end
			holder.Parent = g
			layers[i] = holder
		else
			local f = Instance.new("Frame")
			f.BorderSizePixel = 0
			f.Size = UDim2.fromScale(1, 1)
			f.BackgroundColor3 = Color3.new(sm.color[1], sm.color[2], sm.color[3])
			f.BackgroundTransparency = 1
			f.ZIndex = 5 + i
			f.Parent = g
			layers[i] = f
		end
	end
	return g, layers
end

-- ------------------------------------------------------------------ light presets
local function applyLight(idx)
	local p = META.presets[idx]
	if not p then return end
	Lighting.Ambient = Color3.new(p.ambient[1], p.ambient[2], p.ambient[3])
	Lighting.OutdoorAmbient = Color3.new(p.ambient[1], p.ambient[2], p.ambient[3])
	Lighting.Brightness = p.brightness
	Lighting.ClockTime = p.clock
	Lighting.ColorShift_Top = Color3.new(p.sun[1], p.sun[2], p.sun[3])
	Lighting.EnvironmentDiffuseScale = 0.4
	atmos.Density = p.fog_density
	atmos.Color = Color3.new(p.fog[1], p.fog[2], p.fog[3])
	atmos.Decay = Color3.new(p.fog[1] * 0.6, p.fog[2] * 0.6, p.fog[3] * 0.6)
	atmos.Haze = p.haze
	cc.TintColor = Color3.new(p.tint[1], p.tint[2], p.tint[3])
	cc.Contrast, cc.Saturation, cc.Brightness = p.contrast, p.saturation, p.cc_brightness
	local gl = glowPart:FindFirstChildOfClass("PointLight")
	gl.Color = Color3.new(p.glow[1], p.glow[2], p.glow[3])
	gl.Brightness = p.glow_brightness
	for _, w in ipairs(model.Set:GetChildren()) do
		if w:GetAttribute("window") then
			w.Transparency = p.window_transparency
		end
	end
end

-- ------------------------------------------------------------------ fx parts
local function fxPart(i)
	local part = fxPool[i]
	if part then return part end
	local fm = META.fx[i]
	if fm.shape == "cone" then
		part = Instance.new("WedgePart")
	else
		part = Instance.new("Part")
	end
	part.Anchored, part.CanCollide, part.CanQuery, part.CanTouch, part.CastShadow = true, false, false, false, false
	part.Color = Color3.new(fm.color[1], fm.color[2], fm.color[3])
	part.Material = (fm.emit > 0.2) and Enum.Material.Neon or Enum.Material.SmoothPlastic
	if fm.shape == "sphere" then
		local m = Instance.new("SpecialMesh")
		m.MeshType = Enum.MeshType.Sphere
		m.Parent = part
	end
	part.Parent = model.FX
	fxPool[i] = part
	return part
end

-- ------------------------------------------------------------------ play
local function stop()
	if not running then return end
	running = false
	if conn then conn:Disconnect() conn = nil end
	for i, p in pairs(fxPool) do
		p:Destroy()
		fxPool[i] = nil
	end
	if gui then gui:Destroy() gui = nil end
	if glowPart then glowPart:Destroy() glowPart = nil end
	for _, a in pairs(actors) do
		for _, m in ipairs(a.motors) do m.Transform = CFrame.identity end
	end
	restore()
	model:SetAttribute("Playing", false)
end

local function play()
	if running then return end
	loadAll()
	local cam = workspace.CurrentCamera
	if cam.CameraType ~= Enum.CameraType.Custom and cam.CameraType ~= Enum.CameraType.Scriptable then
		cam.CameraType = Enum.CameraType.Custom
	end
	store()
	running = true
	model:SetAttribute("Playing", true)
	cam.CameraType = Enum.CameraType.Scriptable
	atmos = Instance.new("Atmosphere")
	atmos.Parent = Lighting
	cc = Instance.new("ColorCorrectionEffect")
	cc.Parent = Lighting
	glowPart = Instance.new("Part")
	glowPart.Anchored, glowPart.CanCollide, glowPart.Transparency, glowPart.Size = true, false, 1, Vector3.one
	local pl = Instance.new("PointLight")
	pl.Range = 40
	pl.Parent = glowPart
	glowPart.Parent = model.FX
	local layers
	gui, layers = buildGui()
	local skipBtn = Instance.new("TextButton")
	skipBtn.Size, skipBtn.Position = UDim2.fromOffset(120, 48), UDim2.new(1, -136, 1, -64)
	skipBtn.Text, skipBtn.TextScaled = "Skip (X)", true
	skipBtn.BackgroundColor3, skipBtn.TextColor3 = Color3.new(0.1, 0.1, 0.1), Color3.new(1, 1, 1)
	skipBtn.ZIndex = 100
	skipBtn.Parent = gui
	skipBtn.Activated:Connect(stop)
	gui.Parent = player:WaitForChild("PlayerGui")
	local reduce = GuiService.ReducedMotionEnabled or model:GetAttribute("ReduceFlashes") == true
	local flashCap = reduce and 0.45 or 1
	local O = origin.CFrame
	local lightIdx, li = nil, 1
	local t0 = os.clock()
	local hum = saved.hum
	if hum then hum.Died:Once(stop) end
	conn = RunService.RenderStepped:Connect(function() -- per-frame: camera
		local ok, err = pcall(function()
			local f = math.floor((os.clock() - t0) * FPS)
			if f >= N then stop() return end
			-- light preset for this frame
			while lightTrack[li + 1] and lightTrack[li + 1][1] <= f do li += 1 end
			if lightTrack[li][2] ~= lightIdx then
				lightIdx = lightTrack[li][2]
				applyLight(lightIdx)
			end
			-- camera: x y z qx qy qz qw vfov (positions x100, quaternions x10000, fov x100)
			local c = camTrack[f]
			if c then
				local cf = O * q2cf(c[1] / 100, c[2] / 100, c[3] / 100, c[4] / 1e4, c[5] / 1e4, c[6] / 1e4, c[7] / 1e4)
				cam.CFrame = cf
				cam.Focus = cf * CFrame.new(0, 0, -10)
				cam.FieldOfView = math.clamp(c[8] / 100, 1, 120)
			end
			-- actors: root x y z qx qy qz qw, then qx qy qz qw per joint (Motor6D.Transform)
			local sum, cnt = Vector3.zero, 0
			for id, a in pairs(actors) do
				local r = actorTracks[id][f]
				if r then
					local root = O * q2cf(r[1] / 100, r[2] / 100, r[3] / 100, r[4] / 1e4, r[5] / 1e4, r[6] / 1e4, r[7] / 1e4)
					a.root.CFrame = root
					for j, m in ipairs(a.motors) do
						local b = 7 + (j - 1) * 4
						m.Transform = CFrame.new(0, 0, 0, r[b + 1] / 1e4, r[b + 2] / 1e4, r[b + 3] / 1e4, r[b + 4] / 1e4)
					end
					sum += root.Position
					cnt += 1
				else
					a.root.CFrame = O * CFrame.new(0, -500, 0)
				end
			end
			if cnt > 0 then glowPart.CFrame = CFrame.new(sum / cnt + Vector3.new(0, 2.5, 0)) end
			-- effects: x y z qx qy qz qw sx sy sz alpha (x100 / x1e4 / x100 / x100)
			for i, tr in pairs(fxTracks) do
				local rec = tr.recs and f >= tr.start and tr.recs[f - tr.start + 1]
				if rec and rec[11] > 0 then
					local p = fxPart(i)
					p.Size = Vector3.new(math.max(rec[8] / 100, 0.05), math.max(rec[9] / 100, 0.05), math.max(rec[10] / 100, 0.05))
					p.CFrame = O * q2cf(rec[1] / 100, rec[2] / 100, rec[3] / 100, rec[4] / 1e4, rec[5] / 1e4, rec[6] / 1e4, rec[7] / 1e4)
					p.Transparency = 1 - rec[11] / 100
				elseif fxPool[i] then
					fxPool[i]:Destroy()
					fxPool[i] = nil
				end
			end
			-- screen layers
			for i, tr in ipairs(scrTracks) do
				local a = (f >= tr.start and tr.a[f - tr.start + 1] or 0) / 100
				local sm = META.screen[i]
				local layer = layers[i]
				if sm.kind == "speedlines" then
					layer.Visible = a > 0.05
				elseif sm.kind == "silhouette" then
					layer.BackgroundTransparency = 1
					local on = a > 0.5
					for _, ac in pairs(actors) do
						for _, part in ipairs(ac.model:GetChildren()) do
							if part:IsA("BasePart") and part.Name ~= "HumanoidRootPart" then
								if on then
									part:SetAttribute("col", part:GetAttribute("col") or part.Color)
									part.Color = Color3.new(0, 0, 0)
								elseif part:GetAttribute("col") then
									part.Color = part:GetAttribute("col")
								end
							end
						end
					end
					if on then atmos.Density, atmos.Color, atmos.Haze = 0.9, Color3.new(1, 1, 1), 10 end
				else
					layer.BackgroundTransparency = 1 - math.min(a, flashCap)
				end
			end
		end)
		if not ok then
			warn("[FightPlayer] stopped: " .. tostring(err))
			stop()
		end
	end)
end

-- ------------------------------------------------------------------ start button
local function startGui()
	local g = Instance.new("ScreenGui")
	g.Name = "FightPlayerStart"
	g.ResetOnSpawn = false
	local b = Instance.new("TextButton")
	b.Size, b.Position = UDim2.fromOffset(220, 56), UDim2.new(0.5, -110, 1, -90)
	b.Text, b.TextScaled = "Play fight (" .. META.rig .. ")  [P]", true
	b.BackgroundColor3, b.TextColor3 = Color3.new(0.12, 0.12, 0.14), Color3.new(1, 1, 1)
	b.Parent = g
	b.Activated:Connect(play)
	g.Parent = player:WaitForChild("PlayerGui")
	model:GetAttributeChangedSignal("Playing"):Connect(function()
		g.Enabled = not model:GetAttribute("Playing")
	end)
end

inputConn = UIS.InputBegan:Connect(function(input, processed)
	if processed then return end
	if input.KeyCode == Enum.KeyCode.P then play() elseif input.KeyCode == Enum.KeyCode.X then stop() end
end)
startGui()
if model:GetAttribute("AutoPlay") then task.delay(2, play) end
