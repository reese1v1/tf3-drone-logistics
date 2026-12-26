local vec3 = require "::/scripts/vec3.tl"
local transf = require "::/scripts/mat4.tl"
local laneutil = require "::/scripts/construction/laneutil.lua"
local modulesutil = require "::/scripts/construction/modulesutil.lua"

local CFG = {
	filterTag = "drone",
	cargoClassesIncluded = { "GOODS" },
	depotCapacity = 8,
	maintenancePool = 6,
	depotCatchmentRadius = 800,
	stationCatchmentRadius = 200,
	stationPoolCapacity = 120,
	terminalCapacity = 40,
	baseCost = 180000,
	perExtraPadCost = 45000,
	baseMaintenanceCost = 16000,
	perExtraPadMaintenanceCost = 6000,
	noiseBase = 12,
	noiseCrowded = 24,
}

-- Anchor coordinates matching custom Blender 38m x 32m drone_hub.mdl
-- (hub_apron [-19, 19] x [-16, 16], main D pad center at (-9.0, 1.0, 0.0))
local PRIMARY_PAD_CENTER = { -9.0, 1.0, 0.0 }
local HANGAR_TAXI_NODE = { 1.0, 1.0, 0.0 }
local CARGO_ACCESS_NODE = { 0.0, -15.5, 0.0 }
local PAD_MOD_HALF = 8.0
local PAD_MOD_CIRCLE_Y = 0.35

-- Extra initial pads (placed as 16m x 16m drone_pad_module.mdl adjacent to hub, zero overlap)
local EXTRA_PAD_POSITIONS = {
	{ -29.0,  0.0, 0.0 }, -- Pad 2: west of hub (x in [-37, -21], y in [-8, 8])
	{ -10.0, 26.0, 0.0 }, -- Pad 3: north-west of hub (x in [-18, -2], y in [18, 34])
	{   8.0, 26.0, 0.0 }, -- Pad 4: north-east of hub (x in [0, 16], y in [18, 34])
}

-- 6 expandable drone_landing_module slots (16m x 16m each, strictly outside hub & initial pads 2..4)
local MODULE_SLOTS = {
	{ id = 1000, pos = { -29.0,  26.0, 0.0 }, rotZ = 0.0 },
	{ id = 1001, pos = { -29.0,  44.0, 0.0 }, rotZ = 0.0 },
	{ id = 1002, pos = { -10.0,  44.0, 0.0 }, rotZ = 0.0 },
	{ id = 1003, pos = {   8.0,  44.0, 0.0 }, rotZ = 0.0 },
	-- East expansion row (rotZ = -90 deg so local -Y faces west toward hub)
	{ id = 1004, pos = {  29.0,   8.0, 0.0 }, rotZ = -math.pi * 0.5 },
	{ id = 1005, pos = {  29.0, -10.0, 0.0 }, rotZ = -math.pi * 0.5 },
}

local function addPad(stationSubconstruction, station, x, y, z, primaryPersonLaneIdx, isPrimary)
	local cy = isPrimary and y or (y + PAD_MOD_CIRCLE_Y)
	local padPersonLaneIdx = primaryPersonLaneIdx

	if not isPrimary then
		-- Extra initial pad uses custom 16m x 16m drone_pad_module.mdl with asphalt groundFace (clears grass) + flat terrain alignment
		table.insert(stationSubconstruction.models, {
			id = "models/drone_pad_module.mdl",
			transf = transf.rotZTransl(0, vec3.new(x, y, z)),
		})
		table.insert(stationSubconstruction.groundFaces, {
			face = {
				{ x - PAD_MOD_HALF, y - PAD_MOD_HALF, z, 1.0 },
				{ x + PAD_MOD_HALF, y - PAD_MOD_HALF, z, 1.0 },
				{ x + PAD_MOD_HALF, y + PAD_MOD_HALF, z, 1.0 },
				{ x - PAD_MOD_HALF, y + PAD_MOD_HALF, z, 1.0 },
			},
			modes = {
				{ type = "FILL", key = "::/terrain/materials/asphalt_01/asphalt_01.gtex" },
			},
		})
		table.insert(stationSubconstruction.terrainAlignmentLists, {
			type = "EQUAL",
			faces = {
				{
					{ x - PAD_MOD_HALF, y - PAD_MOD_HALF, z },
					{ x + PAD_MOD_HALF, y - PAD_MOD_HALF, z },
					{ x + PAD_MOD_HALF, y + PAD_MOD_HALF, z },
					{ x - PAD_MOD_HALF, y + PAD_MOD_HALF, z },
				},
			},
			slopeLow = 0.3,
			slopeHigh = 0.6,
		})

		local padPersonCurve = {
			{ { x, y - 5.0, z }, { x, y - 5.0, z }, CARGO_ACCESS_NODE, CARGO_ACCESS_NODE },
		}
		local padPersonLane = laneutil.createLane(padPersonCurve, { "PERSON", "CARGO" }, 10, 8, false)
		padPersonLane.transf = transf.identity()
		table.insert(stationSubconstruction.laneLists, padPersonLane)
		padPersonLaneIdx = #stationSubconstruction.laneLists - 1

		local taxiCurve = {
			{ HANGAR_TAXI_NODE, HANGAR_TAXI_NODE, { x, cy - 3.0, z }, { x, cy - 3.0, z } },
		}
		local taxiLane = laneutil.createLane(taxiCurve, { "HELICOPTER" }, 10, 8, false)
		taxiLane.transf = transf.identity()
		table.insert(stationSubconstruction.laneLists, taxiLane)
	end

	-- Two separate HELICOPTER laneLists matching vanilla heliport.script.lua & Stage 1/2 working layout:
	--   l1: LANDING entry (x, cy - 3.0) -> pad center (x, cy)
	--   l2: pad center (x, cy) -> TAKEOFF exit (x, cy + 3.0)
	local l1Curve = {
		{ { x, cy - 3.0, z }, { x, cy - 3.0, z }, { x, cy, z }, { x, cy, z } },
	}
	local l2Curve = {
		{ { x, cy, z }, { x, cy, z }, { x, cy + 3.0, z }, { x, cy + 3.0, z } },
	}
	local l1 = laneutil.createLane(l1Curve, { "HELICOPTER" }, 30, 8, false)
	l1.transf = transf.identity()
	table.insert(stationSubconstruction.laneLists, l1)
	local l1Idx = #stationSubconstruction.laneLists - 1

	local l2 = laneutil.createLane(l2Curve, { "HELICOPTER" }, 30, 8, false)
	l2.transf = transf.identity()
	table.insert(stationSubconstruction.laneLists, l2)
	local l2Idx = #stationSubconstruction.laneLists - 1

	local personEdges = isPrimary
		and { { padPersonLaneIdx, 0 }, { padPersonLaneIdx, 1 } }
		or { { padPersonLaneIdx, 0 } }
	local personNodes = isPrimary
		and { { padPersonLaneIdx, 2 } }
		or { { padPersonLaneIdx, 0 } }

	table.insert(station.terminals, {
		passengers = false,
		cargo = true,
		cargoLoad = true,
		cargoUnload = true,
		passengersLoad = false,
		passengersUnload = false,
		personEdges = personEdges,
		personNodes = personNodes,
		vehicleNode = { l2Idx, 0 },
		transportModes = { "HELICOPTER" },
		capacity = CFG.terminalCapacity,
		-- Prevent TF3 line_manager_panel.tl:251 crash on cargo-only terminals (getCargoClassId(nil))
		cargoTransferSpeeds = {
			{
				cargoTypeSet = {
					cargoClassesIncluded = { "UNIVERSAL" },
				},
				loadSpeedModifier = 1.0,
				length = 24.0,
			},
		},
	})

	table.insert(stationSubconstruction.runways, {
		type = "LANDING",
		node = { l1Idx, 0 },
		edges = { { l1Idx, 0 } },
	})
	table.insert(stationSubconstruction.runways, {
		type = "TAKEOFF",
		node = { l2Idx, 1 },
		edges = { { l1Idx, 0 }, { l2Idx, 0 } },
	})
end

function data()
	return {
		updateFn = function(captureParams, params)
			local result = {}

			-- Determine pad count from 1-based parameter index (1 -> 1, 2 -> 2, 3 -> 4)
			local padOption = (params and params.padCount) or 1
			local padCount = 1
			if padOption == 2 then
				padCount = 2
			elseif padOption == 3 then
				padCount = 4
			end

			local transportModes = { "HELICOPTER" }

			-- Subconstruction 1: Custom Drone Hangar / Depot (isolated with filterTags = { "drone" })
			local hangarSubconstruction = {
				laneLists = {},
				models = {
					{
						id = "models/drone_hub_hangar.mdl",
						transf = transf.identity(),
					},
				},
				groundFaces = {},
				rules = {},
				tag = 0,
				emissionEmitter = {},
			}

			local hangarCurve1 = {
				{ { 12.0, 1.0, 0.0 }, { 12.0, 1.0, 0.0 }, { 1.0, 1.0, 0.0 }, { 1.0, 1.0, 0.0 } },
			}
			-- Connect hangar taxiway directly to primary pad LANDING entry node (-9.0, -2.0, 0.0), matching vanilla heliport.script.lua
			local hangarCurve2 = {
				{ { 1.0, 1.0, 0.0 }, { 1.0, 1.0, 0.0 }, { -9.0, -2.0, 0.0 }, { -9.0, -2.0, 0.0 } },
			}

			local hLane1 = laneutil.createLane(hangarCurve1, transportModes, 30, 8, false)
			hLane1.transf = transf.identity()
			table.insert(hangarSubconstruction.laneLists, hLane1)

			local hLane2 = laneutil.createLane(hangarCurve2, transportModes, 30, 8, false)
			hLane2.transf = transf.identity()
			table.insert(hangarSubconstruction.laneLists, hLane2)

			hangarSubconstruction.depot = {
				capacity = CFG.depotCapacity,
				transportModes = transportModes,
				inNodes = { { 0, 0 } },
				outNodes = { { 0, 0 } },
				catchmentArea = {
					radius = CFG.depotCatchmentRadius,
					position = { 0, 0, 0 },
				},
				maintenancePool = CFG.maintenancePool,
				filterTags = { CFG.filterTag },
			}

			-- Subconstruction 2: Custom 38m x 32m Cargo Transfer Hub + Landing Pads
			local apronFaces = {
				{ { -19.0, -16.0, 0.0 }, { 19.0, -16.0, 0.0 }, { 19.0, 16.0, 0.0 }, { -19.0, 16.0, 0.0 } },
			}

			local stationSubconstruction = {
				runways = {},
				laneLists = {},
				models = {
					{
						id = "models/drone_hub_station.mdl",
						transf = transf.identity(),
					},
				},
				-- Suppress TF3 grass/foliage tufts poking through the 0.08m concrete apron
				groundFaces = {
					{
						face = {
							{ -19.0, -16.0, 0.0, 1.0 },
							{ 19.0, -16.0, 0.0, 1.0 },
							{ 19.0, 16.0, 0.0, 1.0 },
							{ -19.0, 16.0, 0.0, 1.0 },
						},
						modes = {
							{ type = "FILL", key = "::/terrain/materials/asphalt_01/asphalt_01.gtex" },
						},
					},
				},
				terrainAlignmentLists = {
					{
						type = "EQUAL",
						faces = apronFaces,
						slopeLow = 0.3,
						slopeHigh = 0.6,
					},
				},
				tag = 1000,
				emissionEmitter = {},
			}

			local station = {
				terminals = {},
				tag = 1,
				pool = {
					edges = {},
					capacity = CFG.stationPoolCapacity,
				},
				catchmentAreas = {
					{ radius = CFG.stationCatchmentRadius },
				},
			}

			-- Street-edge cargo connection lane along south road boundary (y = -15.5)
			local inCurve = {
				{ { -18.0, -15.5, 0.0 }, { -18.0, -15.5, 0.0 }, { 0.0, -15.5, 0.0 }, { 0.0, -15.5, 0.0 } },
				{ { 0.0, -15.5, 0.0 },   { 0.0, -15.5, 0.0 },   { 18.0, -15.5, 0.0 }, { 18.0, -15.5, 0.0 } },
			}
			local termCurve = {
				{ { 0.0, -15.5, 0.0 },  { 0.0, -15.5, 0.0 },  { -9.0, -12.0, 0.0 }, { -9.0, -12.0, 0.0 } },
				{ { -9.0, -12.0, 0.0 }, { -9.0, -12.0, 0.0 }, { -9.0, -7.0, 0.0 },  { -9.0, -7.0, 0.0 } },
			}

			local inLane = laneutil.createLane(inCurve, { "PERSON", "CARGO" }, 10, 8, true)
			table.insert(stationSubconstruction.laneLists, inLane)

			local termLane = laneutil.createLane(termCurve, { "PERSON", "CARGO" }, 10, 8, false)
			table.insert(stationSubconstruction.laneLists, termLane)
			local personLaneIdx = #stationSubconstruction.laneLists - 1

			-- Primary pad centered on painted D circle (-9.0, 1.0, 0.0)
			addPad(stationSubconstruction, station, PRIMARY_PAD_CENTER[1], PRIMARY_PAD_CENTER[2], PRIMARY_PAD_CENTER[3], personLaneIdx, true)

			-- Optional extra initial pads (placed as custom 16m x 16m drone_pad_module.mdl)
			local extraCount = padCount - 1
			for i = 1, math.min(extraCount, #EXTRA_PAD_POSITIONS) do
				local pos = EXTRA_PAD_POSITIONS[i]
				addPad(stationSubconstruction, station, pos[1], pos[2], pos[3], personLaneIdx, false)
			end

			stationSubconstruction.station = station
			stationSubconstruction.metadata = {
				emissions = {
					{ noise = CFG.noiseBase, pollution = 0 },
					{ noise = CFG.noiseCrowded, pollution = 0 },
				},
			}

			result.subconstructions = {
				hangarSubconstruction,
				stationSubconstruction,
			}

			-- Snap south apron edge (y = -16.0) cleanly outside road sidewalk/border to avoid clipping
			result.snapPoint = {
				transf = transf.rotZTransl(0, vec3.new(0, -21.0, 0)),
				snapToBaseEdgeTypes = { "STREET" },
			}

			result.slots = {}
			for i = 1, #MODULE_SLOTS do
				local s = MODULE_SLOTS[i]
				result.slots[#result.slots + 1] = {
					id = s.id,
					transf = transf.rotZTransl(s.rotZ, vec3.new(s.pos[1], s.pos[2], s.pos[3])),
					type = "drone_landing_module",
					spacing = { 8, 8, 8, 8 },
					height = 12,
				}
			end

			result.cost = CFG.baseCost + extraCount * CFG.perExtraPadCost
			result.maintenanceCost = CFG.baseMaintenanceCost + extraCount * CFG.perExtraPadMaintenanceCost

			result.terminateConstructionHook = function()
				if not (params and params.modules) then
					return
				end
				local moduleEmissions = modulesutil.getModulesEmissions(params.modules, result)
				local baseNoise = CFG.noiseBase + moduleEmissions.noise
				local basePollution = moduleEmissions.pollution
				result.subconstructions[2].metadata.emissions[1].noise = baseNoise
				result.subconstructions[2].metadata.emissions[1].pollution = basePollution
				result.subconstructions[2].metadata.emissions[2].noise = baseNoise * 2
				result.subconstructions[2].metadata.emissions[2].pollution = basePollution * 2
			end

			return result
		end,
	}
end
