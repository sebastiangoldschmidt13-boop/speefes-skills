--!strict
-- What only the player's own machine can do: it owns the character, so a push set on the server is thrown away.
-- Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
local CollectionService = game:GetService("CollectionService")
local player = game:GetService("Players").LocalPlayer
local last: { [Instance]: number } = {}

local function bind(part: Instance)
	if not part:IsA("BasePart") then return end
	part.Touched:Connect(function(hit)
		local character = player.Character
		if not character or not hit:IsDescendantOf(character) or os.clock() - (last[part] or 0) < 0.4 then return end
		local root = character:FindFirstChild("HumanoidRootPart")
		local power = part:FindFirstChild("Power")
		if root and root:IsA("BasePart") then
			last[part] = os.clock()
			local v = root.AssemblyLinearVelocity
			root.AssemblyLinearVelocity = Vector3.new(v.X, if power and power:IsA("NumberValue") then power.Value else 90, v.Z)
		end
	end)
end

for _, part in CollectionService:GetTagged("Bounce") do bind(part) end
CollectionService:GetInstanceAddedSignal("Bounce"):Connect(bind)
