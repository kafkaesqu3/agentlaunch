result = copy.deepcopy(config)
    result.pop("host_imports", None)
+    result.pop("workspaces", None)  # host paths and network policy stay out of guests