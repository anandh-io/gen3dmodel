set(MODULE_NAME Gen3DMonitor)
slicerMacroBuildScriptedModule(
  NAME ${MODULE_NAME}
  SCRIPTS ${MODULE_NAME}.py
  RESOURCES Resources/Icons/Gen3DMonitor.png
  WITH_GENERIC_TESTS
)
