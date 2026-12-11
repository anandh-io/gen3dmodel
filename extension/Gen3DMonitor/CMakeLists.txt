set(MODULE_NAME Gen3DMonitor)
slicerMacroBuildScriptedModule(
  NAME ${MODULE_NAME}
  SCRIPTS ${MODULE_NAME}.py
  RESOURCES
    Resources/Icons/Gen3DMonitor.png
    Resources/Icons/monitor_mouse.svg
    Resources/Icons/monitor_paint.svg
    Resources/Icons/monitor_erase.svg
    Resources/Icons/monitor_undo.svg
    Resources/Icons/monitor_redo.svg
    Resources/Icons/monitor_save.svg
    Resources/Icons/monitor_logout.svg
    Resources/Icons/monitor_reload.svg
    Resources/Icons/monitor_remove.svg
    Resources/Icons/monitor_play.svg
    Resources/Icons/monitor_stop.svg
  WITH_GENERIC_TESTS
)
