local MOD_ID = "drone_logistics_1"

-- Orders must match mod.json params[].values (1-based indices)
local CARGO_CLASSES = {
	{ "GOODS" },     -- 1: GOODS only (16 urban/light cargo types)
	{ "UNIVERSAL" }, -- 2: UNIVERSAL (all 36 cargo types)
}
local CAP_MULTS = { 1, 2, 4 }
local YEARS = { 1950, 2000, 1850, 2020 }

local state = {
	cargoClasses = CARGO_CLASSES[1],
	capacityMult = CAP_MULTS[1],
	yearFrom = YEARS[4],
}

local function findParams(...)
	local ids = { MOD_ID }
	local ok, cur = pcall(getCurrentModId)
	if ok and type(cur) == "string" then
		ids[#ids + 1] = cur
	end
	for i = 1, select("#", ...) do
		local t = select(i, ...)
		if type(t) == "table" then
			for _, id in ipairs(ids) do
				if type(t[id]) == "table" then
					return t[id]
				end
			end
			if t.cargoMode ~= nil or t.capacityMult ~= nil or t.yearFrom ~= nil then
				return t
			end
		end
	end
	return nil
end

local function pick(tbl, val, fallback)
	if type(val) ~= "number" then
		return fallback
	end
	local idx = math.floor(val + 0.5)
	return tbl[idx] or fallback
end

local function modifyModel(fileName, data)
	if type(fileName) ~= "string" then
		return data
	end
	local isBase = string.find(fileName, "vehicle/drone/delivery_drone.mdl", 1, true) ~= nil
	local isVariant = string.match(fileName, "vehicle/drone/delivery_drone_[a-z]+%.mdl$") ~= nil
	if not isBase and not isVariant then
		return data
	end
	local md = data and data.metadata
	if not md then
		return data
	end

	-- Only tune safe non-physics fields (preserve Stage 1 verified airVehicle/boundingInfo/collider/wheels!)
	local tv = md.transportVehicle
	if tv then
		if isBase then
			print(string.format("[%s] base drone model path: %s", MOD_ID, fileName))
		elseif isVariant then
			-- Match TF3 native variant grouping key to the exact virtual path of delivery_drone.mdl
			local parentPath = string.gsub(fileName, "delivery_drone_[a-z]+%.mdl$", "delivery_drone.mdl")
			tv.groupFileName = parentPath
			print(string.format("[%s] variant drone %s -> group=%s", MOD_ID, fileName, parentPath))
		end

		if tv.compartments then
			for _, comp in ipairs(tv.compartments) do
				for _, lc in ipairs(comp.loadConfigs or {}) do
					local ce = lc.cargoEntry
					if ce then
						if type(ce.capacity) == "number" then
							ce.capacity = ce.capacity * state.capacityMult
						end
						-- Keep each variant's dedicated cargo class (UNIVERSAL / GOODS / BULK / LIQUID / FLATBED)
					end
				end
			end
		end
	end

	if md.loadIndicator and md.loadIndicator.configs and md.loadIndicator.configs.bay_0 and md.loadIndicator.configs.bay_0.cargoBay then
		local cb = md.loadIndicator.configs.bay_0.cargoBay
		if type(cb.capacity) == "number" then
			cb.capacity = cb.capacity * state.capacityMult
		end
	end

	if md.availability then
		md.availability.yearFrom = state.yearFrom
	end

	return data
end

local function modifyConstruction(fileName, data)
	if type(fileName) ~= "string" then
		return data
	end
	local isHub = string.find(fileName, "stations/drone/drone_hub.con", 1, true) ~= nil
	local isDropoff = string.find(fileName, "stations/drone/drone_dropoff.con", 1, true) ~= nil
	if not isHub and not isDropoff then
		return data
	end

	if data.description and data.description.cargoTypeSet then
		data.description.cargoTypeSet.cargoClassesIncluded = { "UNIVERSAL" }
	end
	if data.availability then
		data.availability.yearFrom = state.yearFrom
	end

	return data
end

local function modifyModule(fileName, data)
	if type(fileName) ~= "string" then
		return data
	end
	if string.find(fileName, "stations/drone/drone_pad.module", 1, true) == nil then
		return data
	end
	if data and data.availability then
		data.availability.yearFrom = state.yearFrom
		print(string.format("[%s] module %s -> yearFrom=%d", MOD_ID, fileName, state.yearFrom))
	end
	return data
end

function data()
	return {
		runFn = function(...)
			local p = findParams(...)
			if p then
				state.cargoClasses = pick(CARGO_CLASSES, p.cargoMode, CARGO_CLASSES[1])
				state.capacityMult = pick(CAP_MULTS, p.capacityMult, CAP_MULTS[1])
				state.yearFrom = pick(YEARS, p.yearFrom, YEARS[4])
			end
			print(string.format(
				"[%s] Stage 2 params: cargo=%s, capacityMult=%dx, yearFrom=%d",
				MOD_ID,
				state.cargoClasses[1],
				state.capacityMult,
				state.yearFrom
			))
			addModifier("loadModel", modifyModel)
			addModifier("loadConstruction", modifyConstruction)
			addModifier("loadModule", modifyModule)
		end,
	}
end
