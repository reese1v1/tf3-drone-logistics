local vec3 = require "::/scripts/vec3.tl"
local transf = require "::/scripts/mat4.tl"
local laneutil = require "::/scripts/construction/laneutil.lua"

local CFG = {
	filterTag = "drone",
	maintCatchmentRadius = 500,
	maintenancePool = 2,
	catchmentRadius = 160,
	poolCapacity = 40,
	terminalCapacity = 30,
	-- Enforce one-way unload-only urban drop-off point
	cargoLoad = false,
	cargoUnload = true,
	cost = 35000,
	maintenanceCost = 4000,
	noiseBase = 3,
	noiseCrowded = 6,
}

local function makeScaleTransf(s, tx, ty, tz)
	return {
		s, 0, 0, 0,
		0, s, 0, 0,
		0, 0, s, 0,
		tx or 0, ty or 0, tz or 0, 1,
	}
end

function data()
	return {
		updateFn = function(captureParams, params)
			local result = {}

			-- Subconstruction 1: Maintenance-only drone service depot
			-- Follows vanilla road_maint_station / rail_maint_station / water_maint_station:
			-- omitting capacity/inNodes/outNodes keeps hasDepot=false so vehicle purchase UI stays closed.
			local maintSubconstruction = {
				laneLists = {},
				models = {
					-- Roadside maintenance/parcel buffer boxes (also prevents "Empty subconstruction" rejection)
					{
						id = "::/assets/buildings/ind/boxes/box_metal.mdl",
						transf = makeScaleTransf(1.0, 4.2, -4.4, 0.0),
					},
					{
						id = "::/assets/buildings/ind/boxes/box_metal.mdl",
						transf = makeScaleTransf(1.0, 2.8, -4.4, 0.0),
					},
				},
				groundFaces = {},
				rules = {},
				tag = 0,
				emissionEmitter = {},
				depot = {
					transportModes = { "HELICOPTER" },
					filterTags = { CFG.filterTag },
					maintenancePool = CFG.maintenancePool,
					catchmentArea = {
						radius = CFG.maintCatchmentRadius,
						position = { 0, 0, 0 },
					},
				},
			}

			local padFaces = {
				{ { -6.0, -6.0, 0.0 }, { 6.0, -6.0, 0.0 }, { 6.0, 6.0, 0.0 }, { -6.0, 6.0, 0.0 } },
			}

			-- Subconstruction 2: Unload-only urban cargo drop-off station (12m x 12m)

			local stationSubconstruction = {
				runways = {},
				laneLists = {},
				models = {
					-- Scaled-down vanilla helipad marker as compact urban drone pad placeholder
					{
						id = "::/stations/air/helipad/helipad_sm.mdl",
						transf = makeScaleTransf(0.55, 0.0, 0.0, 0.02),
					},
				},
				groundFaces = {
					{
						face = {
							{ -6.0, -6.0, 0.0, 1.0 },
							{ 6.0, -6.0, 0.0, 1.0 },
							{ 6.0, 6.0, 0.0, 1.0 },
							{ -6.0, 6.0, 0.0, 1.0 },
						},
						modes = {
							{ type = "FILL", key = "::/stations/air/helipad/helipad.gtex" },
						},
					},
				},
				terrainAlignmentLists = {
					{
						type = "EQUAL",
						faces = padFaces,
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
					capacity = CFG.poolCapacity,
				},
				catchmentAreas = {
					{ radius = CFG.catchmentRadius },
				},
			}

			-- Street-edge cargo connection lane (linkable = true so nearby street buildings receive deliveries)
			local inCurve = {
				{ { -5.5, -6.0, 0.0 }, { -5.5, -6.0, 0.0 }, { 0.0, -6.0, 0.0 }, { 0.0, -6.0, 0.0 } },
				{ { 0.0, -6.0, 0.0 }, { 0.0, -6.0, 0.0 }, { 5.5, -6.0, 0.0 }, { 5.5, -6.0, 0.0 } },
			}
			local inLane = laneutil.createLane(inCurve, { "PERSON", "CARGO" }, 10, 8, true)
			table.insert(stationSubconstruction.laneLists, inLane)

			-- Dedicated non-linkable terminal waiting lane joined to inLane at (0, -6, 0)
			local termCurve = {
				{ { 0.0, -2.0, 0.0 }, { 0.0, -2.0, 0.0 }, { 0.0, -6.0, 0.0 }, { 0.0, -6.0, 0.0 } },
			}
			local termLane = laneutil.createLane(termCurve, { "PERSON", "CARGO" }, 10, 8, false)
			table.insert(stationSubconstruction.laneLists, termLane)
			local termLaneIdx = #stationSubconstruction.laneLists - 1

			-- Single continuous HELICOPTER laneList matching vanilla ap_terminal_heli.module.lua
			local padLaneCurve = {
				{ { 0.0, -3.0, 0.0 }, { 0.0, -3.0, 0.0 }, { 0.0, 0.0, 0.0 }, { 0.0, 0.0, 0.0 } },
				{ { 0.0,  0.0, 0.0 }, { 0.0,  0.0, 0.0 }, { 0.0, 3.0, 0.0 }, { 0.0, 3.0, 0.0 } },
			}
			local padLane = laneutil.createLane(padLaneCurve, { "HELICOPTER" }, 30, 8, false)
			padLane.transf = transf.identity()
			table.insert(stationSubconstruction.laneLists, padLane)
			local padLaneIdx = #stationSubconstruction.laneLists - 1

			local terminal = {
				passengers = false,
				cargo = true,
				cargoLoad = CFG.cargoLoad,
				cargoUnload = CFG.cargoUnload,
				passengersLoad = false,
				passengersUnload = false,
				personEdges = {
					{ termLaneIdx, 0 },
				},
				personNodes = {
					{ termLaneIdx, 0 },
				},
				vehicleNode = { padLaneIdx, 1 },
				transportModes = { "HELICOPTER" },
				capacity = CFG.terminalCapacity,
			}
			table.insert(station.terminals, terminal)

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

			stationSubconstruction.station = station
			stationSubconstruction.metadata = {
				emissions = {
					{ noise = CFG.noiseBase, pollution = 0 },
					{ noise = CFG.noiseCrowded, pollution = 0 },
				},
			}

			-- Dual subconstructions matching vanilla heliport: { maintSubconstruction, stationSubconstruction }
			result.subconstructions = {
				maintSubconstruction,
				stationSubconstruction,
			}

			-- Snap tightly to adjacent city street
			result.snapPoint = {
				transf = transf.rotZTransl(0, vec3.new(0, -7.5, 0)),
				snapToBaseEdgeTypes = { "STREET" },
			}

			result.cost = CFG.cost
			result.maintenanceCost = CFG.maintenanceCost

			return result
		end,
	}
end
