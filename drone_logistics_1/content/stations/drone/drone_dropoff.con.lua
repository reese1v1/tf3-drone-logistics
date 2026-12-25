function data()
	return {
		configureLayerScript = {
			fileName = "::/gui/construction/construction_desc_layers.script@configureDefaultLayerFn",
			params = {
				heightmapContours = true,
			},
		},
		configureHudIconsScript = {
			fileName = "::/gui/construction/construction_desc_hud_icons.script@configureStationHudIconsFn",
			params = {
				cargo = true,
			},
		},
		namePrefix = _("DRONE_DROPOFF_NAME_PREFIX"),
		subConstructionNamePrefix = "{constructionName}",
		description = {
			name = _("DRONE_DROPOFF_NAME"),
			description = _("DRONE_DROPOFF_DESCRIPTION"),
			icon = "::/stations/air/helipad/helipad.tga",
			previewIcon = "::/stations/air/helipad_preview.tga",
			attributes = {
				noise = { 3, -1 },
				pollution = { 0, -1 },
				maintenanceCost = { 4000, -1 },
				cost = { 45000, -1 },
			},
			cargoTypeSet = {
				cargoClassesIncluded = { "GOODS" },
				cargoClassesExcluded = {},
				cargoTypesIncluded = {},
				cargoTypesExcluded = {},
			},
		},
		availability = {
			yearFrom = 1950,
			yearTo = 0,
			notificationGroup = "helicopterBuildings",
			notificationSortKey = 65,
		},
		soundConfig = {
			soundSet = { name = "" },
			effects = {
				select = {
					"::/stations/air/sound/selected_helipad.wav",
				},
			},
			builderAudioRes = "::/gui/construction/sound/buildoze_construction_small.builder_audio",
		},
		order = 7200,
		params = {},
		updateScript = {
			fileName = "drone_dropoff.script@updateFn",
			params = {},
		},
		menuCategory = {
			categories = {
				{
					category = "air_buildings",
					order = 21000,
				},
			},
		},
	}
end
