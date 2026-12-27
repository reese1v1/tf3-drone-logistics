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
        stationPoolCapacity = 0, -- TF3 pool.capacity / terminal.capacity represent passenger waiting capacity only
        terminalCapacity = 0,
        terminalLength = 24,
        stationLoadSpeedModifier = 1.5,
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
        poolCapacity = 0, -- TF3 pool.capacity / terminal.capacity represent passenger waiting capacity only
        terminalCapacity = 0,
        stationLoadSpeedModifier = 1.5,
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
        scale = 0.50,
        capacity = 24, -- displayed as 6 cargo units in TF3 UI (internal 4:1 ratio)
        price = 60000,
        runningCosts = 12000,
        -- Specialized pods load 2x faster than Universal (matches vanilla faw_jiefang_j6p 10 vs 5)
        loadSpeedUniversal = 4,
        loadSpeedSpecialized = 8,
        topSpeed = 41.6667, -- 150 km/h
        -- Physics tuned from kaman_k_max envelope (keep weightEmpty=2300 & unscaled bounds/wheels!)
        maxThrust = 300000,
        timeToFullThrust = 0.25,
        weightEmpty = 2300,
        lifespan = 18250, -- ~50 years
        noiseScore = 6,
        pollutionScore = 0,
        yearFrom = 1950,
        yearTo = 0,
        variants = { "universal", "goods", "bulk", "liquid", "flatbed" },
    },
}
