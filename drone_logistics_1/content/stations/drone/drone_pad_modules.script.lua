local transf = require "::/scripts/mat4.tl"
local laneutil = require "::/scripts/construction/laneutil.lua"

-- Hub-space anchor nodes matching drone_hub.script.lua:
--   hangar_02 north endpoint (in subconstructions[1])
--   inLane / termLane cargo junction (in subconstructions[2])
local HANGAR_TAXI_NODE = { -14.0, 21.5, 0.0 }
local CARGO_ACCESS_NODE = { -47.0, -15.0, 0.0 }

-- Local module footprint (16m x 16m, matches slot spacing = { 8, 8, 8, 8 })
local PAD_HALF = 8.0
local DEFAULT_TERMINAL_CAPACITY = 40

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
			id = "::/stations/air/helipad/helipad_sm.mdl",
			transf = makeScaleTransf(0.55, 0.0, 0.0, 0.02),
		},
		{
			id = "::/assets/buildings/ind/boxes/box_metal.mdl",
			transf = makeScaleTransf(1.0, 4.2, -4.4, 0.0),
		},
		{
			id = "::/assets/buildings/ind/boxes/box_metal.mdl",
			transf = makeScaleTransf(1.0, 2.8, -4.4, 0.0),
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

	-- 2. Ground face & terrain alignment (16m x 16m flat concrete pad)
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
			{ type = "FILL", key = "::/stations/air/helipad/helipad.gtex" },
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
	local worldPerson = transformPoint(tf, 0.0, -5.0, 0.0)
	local padPersonCurve = {
		{ worldPerson, worldPerson, CARGO_ACCESS_NODE, CARGO_ACCESS_NODE },
	}
	local padPersonLane = laneutil.createLane(padPersonCurve, { "PERSON", "CARGO" }, 10, 8, false)
	padPersonLane.transf = transf.identity()
	table.insert(stationSubconstruction.laneLists, padPersonLane)
	local padPersonLaneIdx = #stationSubconstruction.laneLists - 1

	-- 4. Dedicated hub-space HELICOPTER taxi lane linking hangar north apron to pad landing entry
	local worldLanding = transformPoint(tf, 0.0, -3.0, 0.0)
	local taxiCurve = {
		{ HANGAR_TAXI_NODE, HANGAR_TAXI_NODE, worldLanding, worldLanding },
	}
	local taxiLane = laneutil.createLane(taxiCurve, { "HELICOPTER" }, 10, 8, false)
	taxiLane.transf = transf.identity()
	table.insert(stationSubconstruction.laneLists, taxiLane)

	-- 5. Single continuous HELICOPTER pad laneList (Stage 1 verified ap_terminal_heli pattern)
	local padLaneCurve = {
		{ { 0.0, -3.0, 0.0 }, { 0.0, -3.0, 0.0 }, { 0.0, 0.0, 0.0 }, { 0.0, 0.0, 0.0 } },
		{ { 0.0,  0.0, 0.0 }, { 0.0,  0.0, 0.0 }, { 0.0, 3.0, 0.0 }, { 0.0, 3.0, 0.0 } },
	}
	local padLane = laneutil.createLane(padLaneCurve, { "HELICOPTER" }, 30, 8, false)
	padLane.transf = tf
	table.insert(stationSubconstruction.laneLists, padLane)
	local padLaneIdx = #stationSubconstruction.laneLists - 1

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
		vehicleNode = { padLaneIdx, 1 },
		transportModes = { "HELICOPTER" },
		capacity = terminalCapacity,
	})

	table.insert(stationSubconstruction.runways, {
		type = "LANDING",
		node = { padLaneIdx, 0 },
		edges = { { padLaneIdx, 0 } },
	})
	table.insert(stationSubconstruction.runways, {
		type = "TAKEOFF",
		node = { padLaneIdx, 3 },
		edges = { { padLaneIdx, 1 } },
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
