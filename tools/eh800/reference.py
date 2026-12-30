"""Portable integer reference implementation generated only from validated numeric fields."""


def c_header(project):
    def array(key):
        return ", ".join(map(str, project[key]))

    times = ", ".join(str(d * 1440 + h * 60 + m) for d, h, m, _ in project["week"])
    levels = ", ".join(str(event[3]) for event in project["week"])
    low, high = project["limits_dC"]
    return f"""/* Open HVAC L1 reference model. Generated from a private project.
 * No hardware drivers or actuator commands. Not an Ouman firmware image.
 * Inputs and outputs are in tenths of a degree Celsius.
 */
#ifndef OPEN_HVAC_L1_MODEL_H
#define OPEN_HVAC_L1_MODEL_H
#include <stdint.h>

/* Return -1 outside the model. Round the interpolated result to the nearest
 * tenth (ties up). The device's own internal precision is unknown. */
static inline int16_t l1_base_target(int16_t outdoor) {{
    static const int16_t x[5] = {{ {array("outdoor_dC")} }};
    static const int16_t y[5] = {{ {array("supply_dC")} }};
    if (outdoor < x[0] || outdoor > x[4]) return -1;
    for (int i = 1; i < 5; ++i) {{
        if (outdoor <= x[i]) {{
            int32_t dx = (int32_t)x[i] - x[i-1];
            int32_t v = ((int32_t)x[i] - outdoor) * y[i-1]
                      + ((int32_t)outdoor - x[i-1]) * y[i];
            v = (v + dx / 2) / dx;
            if (v < {low}) return {low};
            if (v > {high}) return {high};
            return (int16_t)v;
        }}
    }}
    return -1;
}}

/* Monday 00:00 is minute zero. Wrap to the previous week's final event.
 * Return the raw code. Do not infer a temperature reduction from it. */
static inline int l1_week_code(int minute_of_week) {{
    static const uint16_t at[] = {{ {times} }};
    static const uint8_t code[] = {{ {levels} }};
    if (minute_of_week < 0 || minute_of_week >= 10080) return -1;
    int i = (int)(sizeof(at) / sizeof(at[0])) - 1;
    for (int k = 0; k <= i; ++k)
        if (minute_of_week < at[k]) return code[k ? k-1 : i];
    return code[i];
}}
#endif
"""
