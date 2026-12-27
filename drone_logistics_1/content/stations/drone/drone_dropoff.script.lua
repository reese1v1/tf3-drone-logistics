local vec3 = require "::/scripts/vec3.tl"
local transf = require "::/scripts/mat4.tl"
local laneutil = require "::/scripts/construction/laneutil.lua"

local CFG = {
	filterTag = "drone",
	maintCatchmentRadius = 500,
	maintenancePool = 2,
	catchmentRadius = 160,
	poolCapacity = 0, -- cargo-only: keep 0 so TF3 build menu hides "Passenger Capacity"
	terminalCapacity = 0,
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
					-- Custom Blender maintenance kiosk (also prevents "Empty subconstruction" rejection)
					{
						id = "models/drone_dropoff_maint.mdl",
						transf = transf.identity(),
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
				{ { -4.0, -4.0, 0.0 }, { 4.0, -4.0, 0.0 }, { 4.0, 4.0, 0.0 }, { -4.0, 4.0, 0.0 } },
			}

			-- Subconstruction 2: Ultra-compact unload-only urban cargo drop-off station (8m x 8m)

			local stationSubconstruction = {
				runways = {},
				laneLists = {},
				models = {
					-- Custom Blender 8m x 8m urban drone drop-off pad (concrete apron + D pad + parcel locker + lamps)
					{
						id = "models/drone_dropoff_pad.mdl",
						transf = transf.identity(),
					},
				},
				-- Suppress TF3 grass/foliage tufts poking through the concrete slab
				groundFaces = {
					{
						face = {
							{ -4.0, -4.0, 0.0, 1.0 },
							{ 4.0, -4.0, 0.0, 1.0 },
							{ 4.0, 4.0, 0.0, 1.0 },
							{ -4.0, 4.0, 0.0, 1.0 },
						},
						modes = {
							{ type = "FILL", key = "::/terrain/materials/asphalt_01/asphalt_01.gtex" },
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
				{ { -3.8, -4.0, 0.0 }, { -3.8, -4.0, 0.0 }, { 0.0, -4.0, 0.0 }, { 0.0, -4.0, 0.0 } },
				{ { 0.0, -4.0, 0.0 }, { 0.0, -4.0, 0.0 }, { 3.8, -4.0, 0.0 }, { 3.8, -4.0, 0.0 } },
			}
			local inLane = laneutil.createLane(inCurve, { "PERSON", "CARGO" }, 10, 8, true)
			table.insert(stationSubconstruction.laneLists, inLane)

			-- Dedicated non-linkable terminal waiting lane joined to inLane at (0, -4, 0)
			-- Keep >= 2.2m clear of padLane start (0, -0.8, 0) so PERSON/CARGO and HELICOPTER nodes never merge
			local termCurve = {
				{ { 0.0, -3.0, 0.0 }, { 0.0, -3.0, 0.0 }, { 0.0, -4.0, 0.0 }, { 0.0, -4.0, 0.0 } },
			}
			local termLane = laneutil.createLane(termCurve, { "PERSON", "CARGO" }, 10, 8, false)
			table.insert(stationSubconstruction.laneLists, termLane)
			local termLaneIdx = #stationSubconstruction.laneLists - 1

			-- Single continuous HELICOPTER laneList centered on custom 8m x 8m D landing circle (y = +0.70)
			local padLaneCurve = {
				{ { 0.0, -0.8, 0.0 }, { 0.0, -0.8, 0.0 }, { 0.0, 0.7, 0.0 }, { 0.0, 0.7, 0.0 } },
				{ { 0.0,  0.7, 0.0 }, { 0.0,  0.7, 0.0 }, { 0.0, 2.2, 0.0 }, { 0.0, 2.2, 0.0 } },
			}
			local padLane = laneutil.createLane(padLaneCurve, { "HELICOPTER" }, 100, 8, false)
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

			-- Snap cleanly outside road sidewalk/border to avoid clipping the 8m x 8m apron (3.5m clearance)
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
