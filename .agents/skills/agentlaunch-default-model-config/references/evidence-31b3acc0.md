instead of picking the forst id that contains claude-sonnet, how could i define a default model in my config file

    188:    prefs = ("gpt-", "codex", "sonnet") if agent == "codex" else ("claude-sonnet", "sonnet", "gpt-")
    189:    for term in prefs:
    190:        for model in models:
    191:            if term in model.lower():
    192:                return model
    193:    return models[0]

    154:    preferred = config["model_preferences"].get(agent, {}).get(selected)
    155:    model = model or profile.get("model") or preferred