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
		namePrefix = _("DRONE_HUB_NAME_PREFIX"),
		subConstructionNamePrefix = "{constructionName}",
		description = {
			name = _("DRONE_HUB_NAME"),
			description = _("DRONE_HUB_DESCRIPTION"),
			icon = "::/stations/air/heliport/heliport.tga",
			previewIcon = "::/stations/air/heliport/heliport_preview.tga",
			attributes = {
				noise = { 12, -1 },
				pollution = { 0, -1 },
				maintenanceCost = { 20000, -1 },
				cost = { 220000, -1 },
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
			notificationSortKey = 45,
		},
		soundConfig = {
			soundSet = { name = "" },
			effects = {
				select = {
					"::/stations/air/sound/selected_heliport.wav",
				},
			},
			builderAudioRes = "::/gui/construction/sound/buildoze_construction_large.builder_audio",
		},
		order = 4800,
		params = {
			{
				key = "padCount",
				name = _("DRONE_HUB_PARAM_PADS"),
				values = {
					_("DRONE_HUB_PARAM_PADS_1"),
					_("DRONE_HUB_PARAM_PADS_2"),
					_("DRONE_HUB_PARAM_PADS_4"),
				},
				defaultIndex = 1,
			},
		},
		updateScript = {
			fileName = "drone_hub.script@updateFn",
			params = {},
		},
		menuCategory = {
			categories = {
				{
					category = "air_buildings",
					order = 16000,
				},
			},
		},
	}
end
