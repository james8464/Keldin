# Language selection during import

The original picker test resolved its own copy of the message. It did not check the string passed to NSOpenPanel. The revised test reads the same property the coordinator uses for the panel. The asynchronous import test changes the interface language while a controlled copy is paused. The coordinator must use the current language when the copy finishes.

Both French assertions initially returned English. Resolving the resources with the coordinator’s presentation language fixed the picker and completion status. The same rule now applies to review prompts, reference preparation, offline guidance, and all three paths reporting unverified paper history. The change preserves the import gate, scoped access, file operations and review decisions. All 27 migration tests passed after the fix.
