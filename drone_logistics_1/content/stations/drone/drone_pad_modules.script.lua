local transf = require "::/scripts/mat4.tl"
local laneutil = require "::/scripts/construction/laneutil.lua"

-- Hub-space anchor nodes matching custom 38m x 32m drone_hub.script.lua:
--   hangar door taxi node (in subconstructions[1])
--   inLane / termLane cargo junction (in subconstructions[2])
local HANGAR_TAXI_NODE = { 1.0, 1.0, 0.0 }
local CARGO_ACCESS_NODE = { 0.0, -15.5, 0.0 }

-- Local module footprint (ultra-compact 8m x 8m, D circle center at local y = +0.175)
local PAD_HALF = 4.0
local PAD_CENTER_Y = 0.175
local PAD_LANE_HALF = 1.5
local DEFAULT_TERMINAL_CAPACITY = 0

local function makeScaleTransf(s, tx, ty, tz)
	return {
		s, 0, 0, 0,
		0, s, 0, 0,
		0, 0, s, 0,
		tx or 0, ty or 0, tz or 0, 1,
	}
end

-- Plain-table column-major 4x4 helpers (avoids metatable mismatches if TF3 passes plain tables)
local function mulMat4(a, b)
	local r = {}
	for col = 0, 3 do
		local c = col * 4
		for row = 1, 4 do
			r[c + row] =
				a[row] * b[c + 1] +
				a[row + 4] * b[c + 2] +
				a[row + 8] * b[c + 3] +
				a[row + 12] * b[c + 4]
		end
	end
	return r
end

local function transformPoint(m, x, y, z)
	return {
		m[1] * x + m[5] * y + m[9] * z + m[13],
		m[2] * x + m[6] * y + m[10] * z + m[14],
		m[3] * x + m[7] * y + m[11] * z + m[15],
	}
end

local function getModuleModels()
	return {
		{
			id = "models/drone_pad_module.mdl",
			transf = transf.identity(),
		},
	}
end

local function updateFn(captureParams, result, transform, tag, slotId, _addModelFn, _params)
	local stationSubconstruction = result.subconstructions[2]
	local station = stationSubconstruction.station
	local tf = transform or transf.identity()
	local terminalCapacity = (captureParams and captureParams.terminalCapacity) or DEFAULT_TERMINAL_CAPACITY

	-- 1. Visual models (tagged with module tag so TF3 highlights/removes cleanly)
	if not stationSubconstruction.models then
		stationSubconstruction.models = {}
	end
	local models = getModuleModels()
	for i = 1, #models do
		table.insert(stationSubconstruction.models, {
			id = models[i].id,
			transf = mulMat4(tf, models[i].transf),
			tag = tag,
		})
	end

	-- 2. Ground face (suppresses TF3 grass/foliage tufts poking through the concrete slab) + terrain alignment
	local p1 = transformPoint(tf, -PAD_HALF, -PAD_HALF, 0.0)
	local p2 = transformPoint(tf,  PAD_HALF, -PAD_HALF, 0.0)
	local p3 = transformPoint(tf,  PAD_HALF,  PAD_HALF, 0.0)
	local p4 = transformPoint(tf, -PAD_HALF,  PAD_HALF, 0.0)

	if not stationSubconstruction.groundFaces then
		stationSubconstruction.groundFaces = {}
	end
	table.insert(stationSubconstruction.groundFaces, {
		face = {
			{ p1[1], p1[2], p1[3], 1.0 },
			{ p2[1], p2[2], p2[3], 1.0 },
			{ p3[1], p3[2], p3[3], 1.0 },
			{ p4[1], p4[2], p4[3], 1.0 },
		},
		modes = {
			{ type = "FILL", key = "::/terrain/materials/asphalt_01/asphalt_01.gtex" },
		},
	})

	if not stationSubconstruction.terrainAlignmentLists then
		stationSubconstruction.terrainAlignmentLists = {}
	end
	table.insert(stationSubconstruction.terrainAlignmentLists, {
		type = "EQUAL",
		faces = {
			{ p1, p2, p3, p4 },
		},
		slopeLow = 0.3,
		slopeHigh = 0.6,
	})

	-- 3. Dedicated hub-space PERSON/CARGO branch linking pad waiting node to cargo junction
	local worldPerson = transformPoint(tf, 0.0, -3.2, 0.0)
	local padPersonCurve = {
		{ worldPerson, worldPerson, CARGO_ACCESS_NODE, CARGO_ACCESS_NODE },
	}
	local padPersonLane = laneutil.createLane(padPersonCurve, { "PERSON", "CARGO" }, 10, 8, false)
	padPersonLane.transf = transf.identity()
	table.insert(stationSubconstruction.laneLists, padPersonLane)
	local padPersonLaneIdx = #stationSubconstruction.laneLists - 1

	-- 4. Dedicated hub-space HELICOPTER taxi lane linking hangar apron to pad landing entry
	--    East expansion row (x > 18) routes cleanly around hub_hangar [1.12..17.69] x [-2.83..14.09]
	local worldLanding = transformPoint(tf, 0.0, PAD_CENTER_Y - PAD_LANE_HALF, 0.0)
	local taxiCurve
	if worldLanding[1] > 18.0 then
		local detourY = (worldLanding[2] >= 0.0) and 15.2 or -6.2
		local detourX = 18.2
		taxiCurve = {
			{ HANGAR_TAXI_NODE, HANGAR_TAXI_NODE, { 0.0, detourY, 0.0 }, { 0.0, detourY, 0.0 } },
			{ { 0.0, detourY, 0.0 }, { 0.0, detourY, 0.0 }, { detourX, detourY, 0.0 }, { detourX, detourY, 0.0 } },
			{ { detourX, detourY, 0.0 }, { detourX, detourY, 0.0 }, worldLanding, worldLanding },
		}
	else
		taxiCurve = {
			{ HANGAR_TAXI_NODE, HANGAR_TAXI_NODE, worldLanding, worldLanding },
		}
	end
	local taxiLane = laneutil.createLane(taxiCurve, { "HELICOPTER" }, 60, 8, false)
	taxiLane.transf = transf.identity()
	table.insert(stationSubconstruction.laneLists, taxiLane)

	-- 5. Two separate HELICOPTER laneLists matching vanilla heliport.script.lua & Stage 1/2 working hub
	local l1Curve = {
		{ { 0.0, PAD_CENTER_Y - PAD_LANE_HALF, 0.0 }, { 0.0, PAD_CENTER_Y - PAD_LANE_HALF, 0.0 }, { 0.0, PAD_CENTER_Y, 0.0 }, { 0.0, PAD_CENTER_Y, 0.0 } },
	}
	local l2Curve = {
		{ { 0.0, PAD_CENTER_Y, 0.0 }, { 0.0, PAD_CENTER_Y, 0.0 }, { 0.0, PAD_CENTER_Y + PAD_LANE_HALF, 0.0 }, { 0.0, PAD_CENTER_Y + PAD_LANE_HALF, 0.0 } },
	}
	local l1 = laneutil.createLane(l1Curve, { "HELICOPTER" }, 100, 8, false)
	l1.transf = tf
	table.insert(stationSubconstruction.laneLists, l1)
	local l1Idx = #stationSubconstruction.laneLists - 1

	local l2 = laneutil.createLane(l2Curve, { "HELICOPTER" }, 100, 8, false)
	l2.transf = tf
	table.insert(stationSubconstruction.laneLists, l2)
	local l2Idx = #stationSubconstruction.laneLists - 1

	-- 6. Terminal & LANDING/TAKEOFF runways
	table.insert(station.terminals, {
		passengers = false,
		cargo = true,
		cargoLoad = true,
		cargoUnload = true,
		passengersLoad = false,
		passengersUnload = false,
		personEdges = { { padPersonLaneIdx, 0 } },
		personNodes = { { padPersonLaneIdx, 0 } },
		vehicleNode = { l2Idx, 0 },
		transportModes = { "HELICOPTER" },
		capacity = terminalCapacity,
		-- Prevent TF3 line_manager_panel.tl:251 crash on cargo-only terminals (getCargoClassId(nil))
		cargoTransferSpeeds = {
			{
				cargoTypeSet = {
					cargoClassesIncluded = { "UNIVERSAL" },
				},
				loadSpeedModifier = 1.5,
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

local function getModelsFn(_captureParams, _params)
	return getModuleModels()
end

function data()
	return {
		updateFn = updateFn,
		getModelsFn = getModelsFn,
	}
end
