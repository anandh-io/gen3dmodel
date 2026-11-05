set(MODULE_NAME Gen3DModel)
slicerMacroBuildScriptedModule(
  NAME ${MODULE_NAME}
  SCRIPTS ${MODULE_NAME}.py
  RESOURCES Resources/Icons/${MODULE_NAME}.png
  WITH_GENERIC_TESTS
)
