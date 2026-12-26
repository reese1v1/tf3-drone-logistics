local vec3 = require "::/scripts/vec3.tl"
local transf = require "::/scripts/mat4.tl"
local laneutil = require "::/scripts/construction/laneutil.lua"
local modulesutil = require "::/scripts/construction/modulesutil.lua"

-- Stage 1 MVP placeholder config (mirrors drone_config.lua; loaded directly to avoid mod-id require quirks)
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

-- Extra compact pad offsets (pad 1 keeps exact vanilla heliport coordinates)
local EXTRA_PAD_POSITIONS = {
	{ -29.0, 26.0, 0.0 },
	{ -9.0, 26.0, 0.0 },
	{ -9.0, 3.975, 0.0 },
}

-- Expandable drone_landing_module slot layout (16m x 16m each, spacing = { 8, 8, 8, 8 }).
-- Strictly outside apron [-50, 49] x [-54, 53], heliport.mdl [-1.56, 48.83] x [-15.41, 48.80],
-- heliport_terminal.mdl [-50.73, 47.30] x [-49.57, 21.58], south street (y ~ -60),
-- and initial pads 1..4 (y in [-1.93, 30.54], x in [-36.61, -6.12]).
local MODULE_SLOTS = {
	-- North expansion row (local -Y faces south toward hub)
	{ id = 1000, pos = { -36.0, 62.0, 0.0 }, rotZ = 0.0 },
	{ id = 1001, pos = { -18.0, 62.0, 0.0 }, rotZ = 0.0 },
	{ id = 1002, pos = {   0.0, 62.0, 0.0 }, rotZ = 0.0 },
	{ id = 1003, pos = {  18.0, 62.0, 0.0 }, rotZ = 0.0 },
	-- West expansion row (rotZ = +90 deg so local -Y faces east toward hub)
	{ id = 1004, pos = { -60.0, 34.0, 0.0 }, rotZ = math.pi * 0.5 },
	{ id = 1005, pos = { -60.0, 16.0, 0.0 }, rotZ = math.pi * 0.5 },
}

local function makeScaleTransf(s, tx, ty, tz)
	return {
		s, 0, 0, 0,
		0, s, 0, 0,
		0, 0, s, 0,
		tx or 0, ty or 0, tz or 0, 1,
	}
end

local function addPad(stationSubconstruction, station, x, y, z, primaryPersonLaneIdx, isPrimary)
	local c1 = {
		{ { x, y, z }, { x, y, z }, { x - 1.0, y, z }, { x - 1.0, y, z } },
	}
	local c2 = {
		{ { x - 1.0, y, z }, { x - 1.0, y, z }, { x - 2.5, y, z }, { x - 2.5, y, z } },
	}

	-- Give extra pads their own dedicated PERSON/CARGO lane linked to (-47, -15, 0)
	-- and a HELICOPTER taxi lane linking to the hangar apron (-12, 3.975, 0),
	-- avoiding shared terminal lane collisions when switching alternative terminals.
	local padPersonLaneIdx = primaryPersonLaneIdx
	if not isPrimary then
		local padPersonCurve = {
			{ { x - 3.0, y, z }, { x - 3.0, y, z }, { -47.0, -15.0, z }, { -47.0, -15.0, z } },
		}
		local padPersonLane = laneutil.createLane(padPersonCurve, { "PERSON", "CARGO" }, 10, 8, false)
		padPersonLane.transf = transf.identity()
		table.insert(stationSubconstruction.laneLists, padPersonLane)
		padPersonLaneIdx = #stationSubconstruction.laneLists - 1

		local taxiCurve = {
			{ { -12.0, 3.975, z }, { -12.0, 3.975, z }, { x, y, z }, { x, y, z } },
		}
		local taxiLane = laneutil.createLane(taxiCurve, { "HELICOPTER" }, 10, 8, false)
		taxiLane.transf = transf.identity()
		table.insert(stationSubconstruction.laneLists, taxiLane)
	end

	local l1 = laneutil.createLane(c1, { "HELICOPTER" }, 30, 8, false)
	l1.transf = transf.identity()
	table.insert(stationSubconstruction.laneLists, l1)
	local l1Idx = #stationSubconstruction.laneLists - 1

	local l2 = laneutil.createLane(c2, { "HELICOPTER" }, 30, 8, false)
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

	-- Always place a scaled pad marker directly beneath each terminal center
	-- (so primary pad terminal icon "1" aligns visually with its landing ring)
	table.insert(stationSubconstruction.models, {
		id = "::/stations/air/helipad/helipad_sm.mdl",
		transf = makeScaleTransf(0.55, x - 1.0, y, z + 0.02),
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

			-- Subconstruction 1: Drone Hangar / Depot (isolated with filterTags = { "drone" })
			local hangarSubconstruction = {
				laneLists = {},
				models = {
					{
						id = "::/stations/air/heliport/heliport.mdl",
						transf = transf.identity(),
					},
				},
				groundFaces = {},
				rules = {},
				tag = 0,
				emissionEmitter = {},
			}

			local hangarCurve1 = {
				{ { 48.02200, 3.97500, 0.0 }, { 48.02199, 3.97500, 0.0 }, { 0.23201, 3.97500, 0.0 }, { 0.23200, 3.97500, 0.0 } },
			}
			local hangarCurve2 = {
				{ { 0.23200, 3.97500, 0.0 }, { 0.23200, 3.97500, 0.0 }, { -12.0, 3.97500, 0.0 }, { -12.0, 3.97500, 0.0 } },
				{ { -12.0, 3.97500, 0.0 }, { -12.0, 3.97500, 0.0 }, { -29.0, 3.97500, 0.0 }, { -29.0, 3.97500, 0.0 } },
				{ { -11.93999, 3.97500, 0.0 }, { -14.0, 3.97500, 0.0 }, { -14.0, 7.0, 0.0 } },
				{ { -14.0, 7.0, 0.0 }, { -14.0, 21.5, 0.0 } },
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
					position = { 0, 15, 0 },
				},
				maintenancePool = CFG.maintenancePool,
				filterTags = { CFG.filterTag },
			}

			-- Subconstruction 2: Cargo Transfer Station + Landing Pads
			local apronFaces = {
				{ { -50.0, -54.0, 0.0 }, { 49.0, -54.0, 0.0 }, { 49.0, 53.0, 0.0 }, { -50.0, 53.0, 0.0 } },
			}

			local stationSubconstruction = {
				runways = {},
				laneLists = {},
				models = {
					{
						id = "::/stations/air/heliport/heliport_terminal.mdl",
						transf = transf.identity(),
					},
				},
				groundFaces = {
					{
						face = {
							{ -50.0, -54.0, 0.0, 1.0 },
							{ 49.0, -54.0, 0.0, 1.0 },
							{ 49.0, 53.0, 0.0, 1.0 },
							{ -50.0, 53.0, 0.0, 1.0 },
						},
						modes = {
							{ type = "FILL", key = "::/stations/air/heliport/heliport.gtex" },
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

			-- Cargo access & terminal waiting lanes (matching vanilla heliport coordinates)
			local inCurve = {
				{ { 47.0, -52.0, 0.0 }, { 47.0, -52.0, 0.0 }, { -47.0, -52.0, 0.0 }, { -47.0, -52.0, 0.0 } },
				{ { -47.0, -52.0, 0.0 }, { -47.0, -52.0, 0.0 }, { -47.0, -15.0, 0.0 }, { -47.0, -15.0, 0.0 } },
			}
			local termCurve = {
				{ { -47.0, 21.5, 0.0 }, { -47.0, 21.5, 0.0 }, { -47.0, 3.25, 0.0 }, { -47.0, 3.25, 0.0 } },
				{ { -47.0, 3.25, 0.0 }, { -47.0, 3.25, 0.0 }, { -47.0, -15.0, 0.0 }, { -47.0, -15.0, 0.0 } },
			}

			local inLane = laneutil.createLane(inCurve, { "PERSON", "CARGO" }, 10, 8, true)
			table.insert(stationSubconstruction.laneLists, inLane)

			local termLane = laneutil.createLane(termCurve, { "PERSON", "CARGO" }, 10, 8, false)
			table.insert(stationSubconstruction.laneLists, termLane)
			local personLaneIdx = #stationSubconstruction.laneLists - 1

			-- Primary pad (exact vanilla heliport landing/takeoff coordinates)
			addPad(stationSubconstruction, station, -29.0, 3.975, 0.0, personLaneIdx, true)

			-- Optional extra pads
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

			result.snapPoint = {
				transf = transf.rotZTransl(0, vec3.new(0, -60, 0)),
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

			-- Note: TF3 construction.script.tl automatically calls modulesutil.addCosts(result, mod)
			-- for each installed module (adding metadata.price and metadata.maintenanceCost),
			-- so terminateConstructionHook only accumulates module noise/pollution emissions.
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
