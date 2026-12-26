-- Centralized tuning table for Drone Logistics System (Stage 1 MVP)
-- Stage 2 will expose key multipliers through mod.json params.
return {
    filterTag = "drone",

    cargo = {
        -- "GOODS" (16 urban/light cargo types) or "UNIVERSAL" (all 36 cargo types)
        mode = "GOODS",
        includedClasses = { "GOODS" },
    },

    hub = {
        yearFrom = 1950,
        yearTo = 0,
        depotCapacity = 8,
        maintenancePool = 6,
        depotCatchmentRadius = 800,
        stationCatchmentRadius = 200,
        stationPoolCapacity = 120,
        terminalCapacity = 40,
        terminalLength = 24,
        padCounts = { 1, 2, 4 },
        baseCost = 180000,
        perExtraPadCost = 45000,
        baseMaintenanceCost = 16000,
        perExtraPadMaintenanceCost = 6000,
        noiseBase = 12,
        noiseCrowded = 24,
        pollutionBase = 0,
        pollutionCrowded = 0,
    },

    dropoff = {
        yearFrom = 1950,
        yearTo = 0,
        -- Maintenance-only depot subconstruction (no capacity/inNodes/outNodes -> no drone purchase UI)
        maintCatchmentRadius = 500,
        maintenancePool = 2,
        catchmentRadius = 160,
        poolCapacity = 40,
        terminalCapacity = 30,
        cargoLoad = false,
        cargoUnload = true,
        cost = 35000,
        maintenanceCost = 4000,
        noiseBase = 3,
        noiseCrowded = 6,
        pollutionBase = 0,
        pollutionCrowded = 0,
    },

    drone = {
        scale = 0.38,
        capacity = 12, -- displayed as 3 cargo units in TF3 UI (internal 4:1 ratio)
        price = 180000,
        runningCosts = 15000,
        -- Physics invariant verified in Stage 1:
        -- keep vanilla helicopter envelope (timeToFullThrust = 3, thrust/weight ~11..35, unscaled boundingInfo/collider/wheels)
        -- to prevent LANDING deadlock (state=EN_ROUTE, resLD=true, pathIdx=2).
        loadSpeed = 4,
        topSpeed = 52.7778,
        maxThrust = 80000,
        timeToFullThrust = 3,
        weightEmpty = 2300,
        lifespan = 25000,
        noiseScore = 8,
        pollutionScore = 0,
        yearFrom = 1950,
        yearTo = 0,
    },
}
