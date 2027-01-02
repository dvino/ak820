Русский перевод: [Индикаторы C, W и OS](ru/INDICATORS.md).

# C, W and OS indicators

The indicators work even when key lighting is off. All three are dark before
USB configuration and during USB suspend.

- **C** lights for Caps Lock or Caps Word. Caps Word does not change the
  computer's Caps Lock state.
- **W** stays on whenever a layer above 0 is active, including the default
  layer. With no upper layer active, [GUI lock](GUI-CONTROL.md) makes W
  pulse once every two seconds.
- **OS** normally lights in [Mac mode](MAC-PC.md) and turns off in PC mode.
  `AG_SWAP`, `AG_NORM` and `AG_TOGG` change how Alt and GUI work on both
  sides. The keyboard starts in PC mode after a restart.

Key lighting can highlight the assignments on active layers. In
[Direct mode](DIRECT.md), the computer controls the 82 key colors. These
three indicators keep their own functions in both cases.

## System layout and Caps Word

A compatible AK Configurator can control the OS light and supply the
current English or Russian layout to Caps Word. Choose these options
independently. To use the system language without changing OS, enable
only language sync.

- The application can turn OS on or off, or select a slow pulse. The keyboard
  generates the four-second cycle.
- Language sync changes the [letter rules](CONFIGURATION.md) even during a
  word. It preserves the keyboard's own language choice. It does not start
  Caps Word or switch the computer's layout.

The application refreshes the state once a second. When it releases control,
or after three seconds without an update, OS returns to the current Mac/PC
mode and Caps Word uses the local language again. If the application
cannot identify the layout it can return control to the keyboard.
USB suspend, reset, reconfiguration and Vial unlock clear both overrides.
Reading the state does not extend the timeout.

Classic Vial does not send layout changes. The [FD02 protocol](../web/docs/OS-INDICATOR-PROTOCOL.md)
describes the commands and timing for other applications.
