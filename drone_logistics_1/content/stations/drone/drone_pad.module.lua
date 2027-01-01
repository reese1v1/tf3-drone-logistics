function data()
	return {
		availability = {
			yearFrom = 2020,
			yearTo = 0,
		},
		menuCategory = {
			categories = {
				{
					category = "modules_landing",
					order = 1001,
				},
			},
		},
		description = {
			icon = "drone_pad_module.tga",
			previewIcon = "drone_pad_module_preview.tga",
			name = _("DRONE_PAD_MODULE_NAME"),
			description = _("DRONE_PAD_MODULE_DESCRIPTION"),
			attributes = {
				noise = { 4, -1 },
				pollution = { 0, -1 },
				maintenanceCost = { 6000, -1 },
				cost = { 45000, -1 },
			},
		},
		type = "drone_landing_module",
		updateScript = {
			fileName = "drone_pad_modules.script@updateFn",
			params = {
				terminalCapacity = 0,
			},
		},
		builderAudioRes = "::/gui/construction/sound/buildoze_module.builder_audio",
		getModelsScript = {
			fileName = "drone_pad_modules.script@getModelsFn",
			params = {},
		},
		metadata = {
			price = 45000,
			maintenanceCost = 6000,
			emissionConfig = {
				noise = 4,
				pollution = 0,
			},
		},
	}
end
