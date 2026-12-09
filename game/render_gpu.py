"""Opt-in Hybrid 2A+2B OpenGL 3.3 GPU renderer for the space-shooter game core.

Combines:
- **2B Volumetric 3D backdrop**: ray-marched deep-space canyon / ringed planetoid
  horizon with player-coupled camera parallax, FBM nebula lighting, drifting
  starfield, and optional soft shadow/AO rays.
- **2A 3D-lit entities**: analytical sphere-bumped asteroids, swept-wing player
  starfighter with glowing thrusters & shield aura, crimson enemy drones,
  floating HP bars, and additive plasma projectiles/explosion sparks illuminated
  by dynamic point lights.

Enabled via ``FYP_RENDERER=gpu`` (or ``game.render.set_renderer("gpu")``).
All pure helper functions (:func:`gpu_shader_params`, :func:`pack_scene_uniforms`)
work cleanly without an OpenGL context for unit testing.
"""
from __future__ import annotations

import os
import struct
from typing import Any

MAX_ROCKS = 48
MAX_BOTS = 16
MAX_BULLETS = 32
MAX_PARTICLES = 32

_QUALITY_ORDER = ("low", "medium", "high", "ultra", "stress")
_QUALITY_PRESETS = {
    "low": {"tier": "low", "steps": 12, "octaves": 1, "shadows": 0, "max_lights": 8, "vol_steps": 0},
    "medium": {"tier": "medium", "steps": 24, "octaves": 3, "shadows": 0, "max_lights": 12, "vol_steps": 3},
    "high": {"tier": "high", "steps": 36, "octaves": 4, "shadows": 1, "max_lights": 20, "vol_steps": 6},
    "ultra": {"tier": "ultra", "steps": 60, "octaves": 5, "shadows": 1, "max_lights": 24, "vol_steps": 14},
    "stress": {"tier": "stress", "steps": 80, "octaves": 5, "shadows": 1, "max_lights": 28, "vol_steps": 28},
}

_VERT_SRC = """#version 330 core
in vec2 in_pos;
out vec2 v_uv;
void main() {
    // gl_FragCoord.y=0 (row 0 of fbo.read) -> v_uv.y=0.0 (top of Pygame surface).
    v_uv = in_pos * 0.5 + 0.5;
    gl_Position = vec4(in_pos, 0.0, 1.0);
}
"""

_FRAG_SRC = f"""#version 330 core
#define MAX_ROCKS {MAX_ROCKS}
#define MAX_BOTS {MAX_BOTS}
#define MAX_BULLETS {MAX_BULLETS}
#define MAX_PARTICLES {MAX_PARTICLES}

in vec2 v_uv;
out vec4 fragColor;

uniform vec2 u_res;
uniform float u_time;
uniform int u_steps;
uniform int u_octaves;
uniform int u_shadows;
uniform int u_max_lights;
uniform int u_vol_steps;
uniform float u_game_over;

// vec4(cx_norm, cy_norm, radius_y_norm, hp_or_flag)
uniform vec4 u_player;
uniform vec4 u_rocks[MAX_ROCKS];
uniform vec4 u_bots[MAX_BOTS];
uniform vec4 u_bullets[MAX_BULLETS];
uniform vec4 u_particles[MAX_PARTICLES];
uniform int u_rock_count;
uniform int u_bot_count;
uniform int u_bullet_count;
uniform int u_particle_count;

float hash21(vec2 p) {{
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}}

float hash31(vec3 p) {{
    p = fract(p * 0.1031);
    p += dot(p, p.yzx + 33.33);
    return fract((p.x + p.y) * p.z);
}}

float vnoise2(vec2 p) {{
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}}

float vnoise3(vec3 p) {{
    vec3 i = floor(p);
    vec3 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float n000 = hash31(i);
    float n100 = hash31(i + vec3(1.0, 0.0, 0.0));
    float n010 = hash31(i + vec3(0.0, 1.0, 0.0));
    float n110 = hash31(i + vec3(1.0, 1.0, 0.0));
    float n001 = hash31(i + vec3(0.0, 0.0, 1.0));
    float n101 = hash31(i + vec3(1.0, 0.0, 1.0));
    float n011 = hash31(i + vec3(0.0, 1.0, 1.0));
    float n111 = hash31(i + vec3(1.0, 1.0, 1.0));
    float nx00 = mix(n000, n100, f.x);
    float nx10 = mix(n010, n110, f.x);
    float nx01 = mix(n001, n101, f.x);
    float nx11 = mix(n011, n111, f.x);
    return mix(mix(nx00, nx10, f.y), mix(nx01, nx11, f.y), f.z);
}}

float fbm3(vec3 p) {{
    float v = 0.0;
    v += 0.65 * vnoise3(p);
    v += 0.35 * vnoise3(p * 2.07 + vec3(7.3, 13.1, 5.7));
    return v;
}}

vec3 volumetricNebula(vec3 ro, vec3 rd, int volSteps) {{
    vec3 acc = vec3(0.0);
    if (volSteps <= 0) return acc;
    float stepSz = 0.24;
    for (int i = 0; i < 64; i++) {{
        if (i >= volSteps) break;
        float dist = 0.4 + float(i) * stepSz;
        vec3 p = ro + rd * dist + vec3(0.0, 0.0, u_time * 0.18);
        float d = fbm3(p * 0.85);
        float dens = smoothstep(0.44, 0.88, d) * (1.0 / max(1.0, float(volSteps) * 0.32));
        vec3 tint = mix(vec3(0.06, 0.26, 0.45), vec3(0.32, 0.14, 0.46), clamp(d, 0.0, 1.0));
        acc += tint * dens * 0.36;
    }}
    return acc;
}}

float fbm2(vec2 p, int octaves) {{
    float v = 0.0;
    float a = 0.5;
    mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
    for (int i = 0; i < 6; i++) {{
        if (i >= octaves) break;
        v += a * vnoise2(p);
        p = rot * p * 2.03 + vec2(11.3, 7.1);
        a *= 0.5;
    }}
    return v;
}}

float trenchSdf(vec3 p, int octaves) {{
    // Carved megastructure / asteroid trench beneath camera
    float wave = sin(p.z * 0.28) * 0.55 + cos(p.x * 0.42 + p.z * 0.12) * 0.25;
    float canyon = abs(p.x - wave) - 1.15;
    float ground = p.y + 1.1 - 0.55 * smoothstep(0.0, 2.2, max(0.0, canyon));
    float detail = 0.22 * fbm2(p.xz * 0.75 + vec2(0.0, 1.3), octaves);
    float ribs = 0.06 * smoothstep(0.82, 0.98, sin(p.z * 3.1));
    return ground - detail - ribs;
}}

vec3 trenchNormal(vec3 p, int octaves) {{
    float e = 0.025;
    vec2 k = vec2(1.0, -1.0);
    return normalize(
        k.xyy * trenchSdf(p + k.xyy * e, octaves) +
        k.yyx * trenchSdf(p + k.yyx * e, octaves) +
        k.yxy * trenchSdf(p + k.yxy * e, octaves) +
        k.xxx * trenchSdf(p + k.xxx * e, octaves)
    );
}}

float softShadow(vec3 ro, vec3 rd, int octaves) {{
    float res = 1.0;
    float t = 0.08;
    for (int i = 0; i < 16; i++) {{
        float h = trenchSdf(ro + rd * t, max(1, octaves - 1));
        res = min(res, 6.0 * h / max(t, 0.05));
        t += clamp(h, 0.08, 0.6);
        if (res < 0.02 || t > 5.5) break;
    }}
    return clamp(res, 0.15, 1.0);
}}

vec3 renderBackdrop(vec2 pAspect, float aspect) {{
    vec2 par = (u_player.xy - 0.5) * vec2(0.45 * aspect, 0.35);
    vec3 ro = vec3(par.x, 0.32 - par.y * 0.25, u_time * 1.35);
    vec3 rd = normalize(vec3(pAspect.x + par.x * 0.08, pAspect.y - 0.10, 1.25));

    vec3 sunDir = normalize(vec3(0.45, 0.55, 0.70));
    float sunAmt = max(dot(rd, sunDir), 0.0);

    // Deep-space sky + volumetric nebula clouds + distant ringed planetoid
    vec3 sky = mix(vec3(0.025, 0.04, 0.095), vec3(0.06, 0.11, 0.24), clamp(1.0 - abs(rd.y) * 1.4, 0.0, 1.0));
    float neb = fbm2(rd.xy * 3.4 + vec2(u_time * 0.03, -u_time * 0.02), max(1, u_octaves));
    sky += vec3(0.05, 0.19, 0.32) * pow(max(neb, 0.0001), 1.8) * 0.9;
    sky += vec3(0.28, 0.10, 0.36) * smoothstep(0.55, 0.95, neb) * 0.35;
    sky += vec3(0.45, 0.72, 1.0) * pow(max(sunAmt, 0.0001), 16.0) * 0.35;

    // Parallax star layers
    for (int layer = 0; layer < 2; layer++) {{
        float scale = layer == 0 ? 55.0 : 105.0;
        vec2 suv = (pAspect + par * (0.04 + 0.03 * float(layer)) + vec2(0.0, -u_time * (0.008 + 0.006 * float(layer)))) * scale;
        vec2 sid = floor(suv);
        vec2 sf = fract(suv) - 0.5;
        float rnd = hash21(sid + float(layer) * 19.7);
        if (rnd > 0.972) {{
            float d = length(sf - vec2(rnd - 0.985, fract(rnd * 31.7) - 0.5) * 0.5);
            float twinkle = 0.65 + 0.35 * sin(u_time * 4.0 + rnd * 90.0);
            sky += vec3(0.75, 0.88, 1.0) * (1.0 - smoothstep(0.0, 0.14, d)) * twinkle;
        }}
    }}

    // Distant horizon gas planet + ring in upper-right quadrant
    vec2 planetPos = vec2(0.48 * aspect, 0.24) - par * 0.06;
    vec2 dp = vec2(pAspect.x - planetPos.x, pAspect.y - planetPos.y);
    float pRad = 0.19;
    float pDist = length(dp);
    if (pDist < pRad) {{
        float pz = sqrt(max(0.0, pRad * pRad - pDist * pDist));
        vec3 pn = normalize(vec3(dp, pz));
        float ndl = max(dot(pn, sunDir), 0.0);
        float band = 0.5 + 0.5 * sin(pn.y * 18.0 + fbm2(pn.xy * 6.0, max(1, u_octaves - 1)) * 3.0);
        vec3 pCol = mix(vec3(0.11, 0.24, 0.42), vec3(0.32, 0.58, 0.82), band);
        pCol = pCol * (0.14 + 0.95 * ndl) + vec3(0.20, 0.55, 0.95) * pow(max(1.0 - max(pn.z, 0.0), 0.0001), 3.0) * 0.65;
        sky = pCol;
    }}

    // Ray-march volumetric 3D trench terrain (scaled by u_steps and u_octaves)
    float t = 0.1;
    float hit = 0.0;
    vec3 hitPos = ro;
    float tMax = 18.0;
    for (int i = 0; i < 128; i++) {{
        if (i >= u_steps) break;
        vec3 pos = ro + rd * t;
        float h = trenchSdf(pos, u_octaves);
        if (h < 0.015 * (1.0 + t * 0.15)) {{
            hit = 1.0;
            hitPos = pos;
            break;
        }}
        t += max(0.06, h * 0.72);
        if (t > tMax) break;
    }}

    vec3 col = sky;
    if (hit > 0.5) {{
        vec3 n = trenchNormal(hitPos, max(1, u_octaves - 1));
        float ndl = max(dot(n, sunDir), 0.0);
        float sh = u_shadows > 0 ? softShadow(hitPos + n * 0.04, sunDir, u_octaves) : 1.0;
        vec3 viewDir = -rd;
        vec3 halfV = normalize(sunDir + viewDir);
        float spec = pow(max(dot(n, halfV), 0.0001), 28.0);
        float gridGlow = smoothstep(0.92, 0.99, sin(hitPos.z * 3.1)) * (1.0 - smoothstep(0.0, 0.8, abs(hitPos.x) - 0.6));
        vec3 rockAlbedo = mix(vec3(0.08, 0.10, 0.15), vec3(0.17, 0.22, 0.30), fbm2(hitPos.xz * 1.4, max(1, u_octaves - 1)));
        vec3 lit = rockAlbedo * (0.20 + 0.95 * ndl * sh)
                 + vec3(0.25, 0.45, 0.75) * spec * 0.35
                 + vec3(0.05, 0.65, 0.95) * gridGlow * 0.55;
        float fog = exp(-0.075 * t);
        col = mix(sky, lit, fog);
    }}
    col += volumetricNebula(ro, rd, u_vol_steps);
    return col;
}}

vec3 dynamicPointLights(vec2 uv, vec3 surfPos, vec3 surfNormal, float aspect) {{
    vec3 acc = vec3(0.0);
    // Player engine point light
    vec2 pDelta = vec2((u_player.x - uv.x) * aspect, uv.y - u_player.y);
    float pd2 = dot(pDelta, pDelta) + 0.008;
    vec3 pDir = normalize(vec3(pDelta, 0.12));
    acc += vec3(0.15, 0.75, 1.0) * max(dot(surfNormal, pDir), 0.0) * (0.012 / pd2);

    int budget = u_max_lights;
    int used = 0;
    for (int i = 0; i < MAX_BULLETS; i++) {{
        if (i >= u_bullet_count || used >= budget) break;
        vec4 b = u_bullets[i];
        vec2 d = vec2((b.x - uv.x) * aspect, uv.y - b.y);
        float d2 = dot(d, d) + 0.005;
        if (d2 < 0.12) {{
            vec3 lDir = normalize(vec3(d, 0.08));
            vec3 lCol = b.w > 0.5 ? vec3(1.0, 0.85, 0.35) : vec3(1.0, 0.35, 0.55);
            acc += lCol * max(dot(surfNormal, lDir), 0.0) * (0.0045 / d2);
        }}
        used++;
    }}
    for (int i = 0; i < MAX_PARTICLES; i++) {{
        if (i >= u_particle_count || used >= budget) break;
        vec4 pt = u_particles[i];
        vec2 d = vec2((pt.x - uv.x) * aspect, uv.y - pt.y);
        float d2 = dot(d, d) + 0.006;
        if (d2 < 0.10) {{
            vec3 lDir = normalize(vec3(d, 0.08));
            acc += vec3(1.0, 0.55, 0.18) * pt.w * max(dot(surfNormal, lDir), 0.0) * (0.004 / d2);
        }}
        used++;
    }}
    return acc;
}}

float sdTriangle(vec2 p, vec2 a, vec2 b, vec2 c) {{
    vec2 e0 = b - a, e1 = c - b, e2 = a - c;
    vec2 v0 = p - a, v1 = p - b, v2 = p - c;
    vec2 pq0 = v0 - e0 * clamp(dot(v0, e0) / dot(e0, e0), 0.0, 1.0);
    vec2 pq1 = v1 - e1 * clamp(dot(v1, e1) / dot(e1, e1), 0.0, 1.0);
    vec2 pq2 = v2 - e2 * clamp(dot(v2, e2) / dot(e2, e2), 0.0, 1.0);
    float s = sign(e0.x * e2.y - e0.y * e2.x);
    vec2 d = min(min(vec2(dot(pq0, pq0), s * (v0.x * e0.y - v0.y * e0.x)),
                     vec2(dot(pq1, pq1), s * (v1.x * e1.y - v1.y * e1.x))),
                     vec2(dot(pq2, pq2), s * (v2.x * e2.y - v2.y * e2.x)));
    return -sqrt(d.x) * sign(d.y);
}}

float sdBox(vec2 p, vec2 b) {{
    vec2 d = abs(p) - b;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}}

vec3 drawHpBar(vec3 col, vec2 d, float radius, float hpFrac, vec3 barCol) {{
    if (hpFrac <= 0.0) return col;
    vec2 barPos = vec2(d.x, d.y - radius * 1.42);
    vec2 barHalf = vec2(radius * 1.0, radius * 0.14);
    float box = sdBox(barPos, barHalf);
    if (box < 0.002) {{
        float fracX = clamp((barPos.x + barHalf.x) / max(1e-5, 2.0 * barHalf.x), 0.0, 1.0);
        vec3 fill = fracX <= hpFrac ? barCol : vec3(0.12, 0.14, 0.18);
        float edge = 1.0 - smoothstep(0.0, 0.0018, box);
        col = mix(col, fill, edge * 0.92);
    }}
    return col;
}}

void main() {{
    float aspect = u_res.x / max(1.0, u_res.y);
    // pAspect: y up (+0.5 top .. -0.5 bottom), x scaled by aspect
    vec2 pAspect = vec2((v_uv.x - 0.5) * aspect, 0.5 - v_uv.y);
    vec3 col = renderBackdrop(pAspect, aspect);
    vec3 lightDir = normalize(vec3(-0.45, 0.65, 0.60));
    vec3 viewDir = vec3(0.0, 0.0, 1.0);

    // 1. 3D crater-bumped asteroids with rim + dynamic lighting
    for (int i = 0; i < MAX_ROCKS; i++) {{
        if (i >= u_rock_count) break;
        vec4 rk = u_rocks[i];
        vec2 d = vec2((v_uv.x - rk.x) * aspect, rk.y - v_uv.y);
        float r = max(0.005, rk.z);
        float dist2 = dot(d, d);
        if (dist2 < r * r) {{
            float z = sqrt(max(0.0, r * r - dist2));
            vec3 n = normalize(vec3(d, z));
            // Analytical bump craters + rotation
            float ang = u_time * 0.35 + float(i) * 1.7;
            mat2 rot = mat2(cos(ang), -sin(ang), sin(ang), cos(ang));
            vec3 sp = vec3(rot * n.xy, n.z) * 3.6 + vec3(float(i) * 2.3);
            float bump = vnoise3(sp) * 0.5 + vnoise3(sp * 2.4) * 0.25;
            n = normalize(n + vec3(bump - 0.38, (vnoise3(sp + 5.1) - 0.5) * 0.5, 0.15) * 0.55);

            float ndl = max(dot(n, lightDir), 0.0);
            float rim = pow(max(1.0 - max(dot(n, viewDir), 0.0), 0.0001), 2.5);
            float spec = pow(max(dot(n, normalize(lightDir + viewDir)), 0.0001), 18.0);
            vec3 rockBase = mix(vec3(0.24, 0.21, 0.20), vec3(0.46, 0.41, 0.38), bump);
            vec3 dyn = dynamicPointLights(v_uv, vec3(v_uv, z), n, aspect);
            vec3 rockCol = rockBase * (0.20 + 0.95 * ndl)
                         + vec3(0.55, 0.62, 0.72) * spec * 0.22
                         + vec3(0.18, 0.48, 0.85) * rim * 0.45
                         + dyn;
            float aa = 1.0 - smoothstep(r * 0.93, r, sqrt(dist2));
            col = mix(col, rockCol, aa);
        }}
    }}

    // 2. Crimson enemy drones
    for (int i = 0; i < MAX_BOTS; i++) {{
        if (i >= u_bot_count) break;
        vec4 bt = u_bots[i];
        vec2 d = vec2((v_uv.x - bt.x) * aspect, bt.y - v_uv.y);
        float r = max(0.008, bt.z);
        if (length(d) < r * 2.4) {{
            // Angular hex/diamond drone silhouette
            float hull = sdBox(d, vec2(r * 0.78, r * 0.65)) - r * 0.18;
            float wings = sdTriangle(vec2(abs(d.x), -d.y), vec2(0.0, -r * 0.95), vec2(r * 1.15, r * 0.25), vec2(0.0, r * 0.55));
            float shape = min(hull, wings);
            if (shape < 0.004) {{
                vec3 n = normalize(vec3(d.x / r, d.y / r, 0.85));
                float ndl = max(dot(n, lightDir), 0.0);
                float spec = pow(max(dot(n, normalize(lightDir + viewDir)), 0.0001), 32.0);
                float eye = 1.0 - smoothstep(r * 0.16, r * 0.30, length(d));
                vec3 hullCol = mix(vec3(0.52, 0.11, 0.14), vec3(0.92, 0.28, 0.22), 0.35 + 0.65 * ndl);
                hullCol += vec3(1.0, 0.82, 0.55) * spec * 0.6;
                hullCol = mix(hullCol, vec3(1.0, 0.92, 0.45) * 1.6, eye);
                float aa = 1.0 - smoothstep(0.0, 0.003, shape);
                col = mix(col, hullCol, aa);
            }}
            // Rim glow + HP bar
            col += vec3(0.95, 0.25, 0.20) * exp(-max(shape, 0.0) * 180.0) * 0.30;
            col = drawHpBar(col, d, r, bt.w, vec3(0.95, 0.30, 0.30));
        }}
    }}

    // 3. Player starfighter + thrusters + shield aura
    {{
        vec2 d = vec2((v_uv.x - u_player.x) * aspect, u_player.y - v_uv.y);
        float r = max(0.01, u_player.z);
        if (length(d) < r * 3.0) {{
            // Dual plasma exhaust plume behind ship (-y)
            float pulse = 0.85 + 0.15 * sin(u_time * 32.0);
            vec2 thrL = d - vec2(-r * 0.34, -r * 0.95);
            vec2 thrR = d - vec2( r * 0.34, -r * 0.95);
            float plume = exp(-length(thrL * vec2(2.6, 0.95)) / (r * 0.45 * pulse))
                        + exp(-length(thrR * vec2(2.6, 0.95)) / (r * 0.45 * pulse));
            col += vec3(0.25, 0.85, 1.0) * plume * 0.75;

            // Swept-wing delta fuselage pointing +y
            float body = sdTriangle(d, vec2(0.0, r * 1.15), vec2(-r * 0.95, -r * 0.72), vec2(r * 0.95, -r * 0.72)) - r * 0.06;
            float wing = sdBox(d - vec2(0.0, -r * 0.32), vec2(r * 1.05, r * 0.18)) - r * 0.04;
            float ship = min(body, wing);
            if (ship < 0.004) {{
                vec3 n = normalize(vec3(d.x / r * 1.2, d.y / r * 0.7, 0.95));
                float ndl = max(dot(n, lightDir), 0.0);
                float spec = pow(max(dot(n, normalize(lightDir + viewDir)), 0.0001), 42.0);
                float cockpit = 1.0 - smoothstep(r * 0.18, r * 0.32, length(d * vec2(1.4, 0.85) - vec2(0.0, r * 0.18)));
                vec3 hull = mix(vec3(0.14, 0.42, 0.46), vec3(0.38, 0.86, 0.74), 0.3 + 0.7 * ndl)
                          + vec3(0.85, 0.98, 1.0) * spec * 0.75;
                hull = mix(hull, vec3(0.40, 0.95, 1.0) * 1.45, cockpit);
                float aa = 1.0 - smoothstep(0.0, 0.003, ship);
                col = mix(col, hull, aa);
            }}
            // Energy shield ring + HP bar
            float shieldRing = exp(-abs(length(d) - r * 1.28) * 260.0) * (0.25 + 0.25 * u_player.w);
            col += vec3(0.25, 0.95, 0.72) * shieldRing;
            col = drawHpBar(col, d, r, u_player.w, vec3(0.32, 0.92, 0.50));
        }}
    }}

    // 4. Additive plasma bullets
    for (int i = 0; i < MAX_BULLETS; i++) {{
        if (i >= u_bullet_count) break;
        vec4 b = u_bullets[i];
        vec2 d = vec2((v_uv.x - b.x) * aspect, b.y - v_uv.y);
        float r = max(0.004, b.z);
        float dist = length(d * vec2(1.25, 0.65));
        if (dist < r * 5.0) {{
            vec3 bCol = b.w > 0.5 ? vec3(1.0, 0.90, 0.35) : vec3(1.0, 0.30, 0.52);
            float core = exp(-dist * dist / max(1e-6, r * r * 0.55));
            float halo = exp(-dist / max(1e-4, r * 1.35)) * 0.55;
            col += bCol * (core * 1.5 + halo);
        }}
    }}

    // 5. Additive explosion & spark particles
    for (int i = 0; i < MAX_PARTICLES; i++) {{
        if (i >= u_particle_count) break;
        vec4 pt = u_particles[i];
        vec2 d = vec2((v_uv.x - pt.x) * aspect, pt.y - v_uv.y);
        float r = max(0.003, pt.z);
        float dist = length(d);
        if (dist < r * 4.5) {{
            float glow = exp(-dist / max(1e-4, r * 1.2)) * pt.w;
            col += mix(vec3(1.0, 0.45, 0.12), vec3(1.0, 0.92, 0.55), glow) * glow * 1.2;
        }}
    }}

    // Subtle vignette, ACES-inspired highlight compression, and gamma polish
    vec2 vc = v_uv - 0.5;
    col *= 1.0 - dot(vc, vc) * 0.42;
    if (u_game_over > 0.5) {{
        col = mix(col, vec3(dot(col, vec3(0.3, 0.55, 0.15)), 0.1, 0.1), 0.45);
    }}
    col = (col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14);
    col = pow(max(clamp(col, 0.0, 1.0), vec3(0.0001)), vec3(1.0 / 1.12));
    fragColor = vec4(col, 1.0);
}}
"""


def gpu_shader_params(quality: str | None = None, overdraw: int = 1) -> dict[str, Any]:
    """Map ``(quality, overdraw)`` to shader iteration/detail parameters.

    ``quality`` defaults to ``FYP_GPU_QUALITY`` (or ``"medium"``). ``overdraw``
    escalates the tier cleanly so existing ``render_overdraw`` plans scale GPU
    cost with zero wire schema changes:
      - ``>= 32`` -> at least ``"ultra"``
      - ``>= 8``  -> at least ``"high"``
      - ``>= 2``  -> at least ``"medium"``
    """
    raw_q = (quality if quality is not None else os.environ.get("FYP_GPU_QUALITY", "medium"))
    q = str(raw_q or "medium").strip().lower()
    if q not in _QUALITY_PRESETS:
        q = "medium"

    try:
        od = max(1, int(overdraw))
    except (TypeError, ValueError):
        od = 1

    if od >= 48:
        od_tier = "stress"
    elif od >= 32:
        od_tier = "ultra"
    elif od >= 8:
        od_tier = "high"
    elif od >= 2:
        od_tier = "medium"
    else:
        od_tier = "low"

    rank = max(_QUALITY_ORDER.index(q), _QUALITY_ORDER.index(od_tier))
    tier = _QUALITY_ORDER[rank]
    params = dict(_QUALITY_PRESETS[tier])
    if od > 32:
        params["steps"] = min(128, params["steps"] + (od - 32) // 2)
    return params


def _clamp01(v: float) -> float:
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


def pack_scene_uniforms(game, size=None) -> dict[str, Any]:
    """Pack live ``Game`` simulation state into normalized GPU uniform payloads."""
    workload = getattr(game, "workload", None)
    world_w = float(max(1, getattr(workload, "width", 1600)))
    world_h = float(max(1, getattr(workload, "height", 900)))
    tick_rate = float(max(1, getattr(workload, "tick_rate", 60)))

    def _norm_rect_entity(rect, hp, max_hp):
        cx = _clamp01(float(rect.centerx) / world_w)
        cy = _clamp01(float(rect.centery) / world_h)
        rad = max(0.002, 0.5 * float(max(rect.w, rect.h)) / world_h)
        hp_frac = _clamp01(float(hp) / float(max(1, max_hp))) if max_hp > 0 else 0.0
        return (cx, cy, rad, hp_frac)

    player = game.player
    player_u = _norm_rect_entity(player.rect, player.hp, player.max_hp)

    rocks = []
    for obs in game.obstacles[:MAX_ROCKS]:
        rocks.append(_norm_rect_entity(obs.rect, obs.hp, obs.max_hp))
    rock_count = len(rocks)
    rocks.extend([(0.0, 0.0, 0.0, 0.0)] * (MAX_ROCKS - rock_count))

    bots = []
    for bot in game.bots[:MAX_BOTS]:
        bots.append(_norm_rect_entity(bot.rect, bot.hp, bot.max_hp))
    bot_count = len(bots)
    bots.extend([(0.0, 0.0, 0.0, 0.0)] * (MAX_BOTS - bot_count))

    bullets = []
    for bul in game.bullets[:MAX_BULLETS]:
        r = bul.rect
        cx = _clamp01(float(r.centerx) / world_w)
        cy = _clamp01(float(r.centery) / world_h)
        rad = max(0.002, 0.5 * float(max(r.w, r.h)) / world_h)
        owner = 1.0 if getattr(bul, "owner", "") == "player" else 0.0
        bullets.append((cx, cy, rad, owner))
    bullet_count = len(bullets)
    bullets.extend([(0.0, 0.0, 0.0, 0.0)] * (MAX_BULLETS - bullet_count))

    particles_src = getattr(getattr(game, "effects", None), "particles", ()) or ()
    particles = []
    for pt in particles_src[:MAX_PARTICLES]:
        cx = _clamp01(float(pt.x) / world_w)
        cy = _clamp01(float(pt.y) / world_h)
        rad = max(0.002, float(pt.radius) / world_h)
        life = max(0.0, float(pt.life))
        max_life = max(1e-4, float(getattr(pt, "max_life", 1.0)))
        particles.append((cx, cy, rad, _clamp01(life / max_life)))
    particle_count = len(particles)
    particles.extend([(0.0, 0.0, 0.0, 0.0)] * (MAX_PARTICLES - particle_count))

    return {
        "player": player_u,
        "rocks": rocks,
        "rock_count": rock_count,
        "bots": bots,
        "bot_count": bot_count,
        "bullets": bullets,
        "bullet_count": bullet_count,
        "particles": particles,
        "particle_count": particle_count,
        "time_s": float(getattr(game, "tick", 0)) / tick_rate,
        "game_over": 1.0 if getattr(game, "game_over", False) else 0.0,
    }


def _pack_vec4_array(items: list[tuple[float, float, float, float]]) -> bytes:
    flat = []
    for x, y, z, w in items:
        flat.extend((float(x), float(y), float(z), float(w)))
    return struct.pack(f"{len(flat)}f", *flat)


class _GpuRenderer:
    """Thread-local ModernGL standalone context + FBO cache."""

    def __init__(self):
        import moderngl

        self.ctx = None
        for factory in (
            lambda: moderngl.create_standalone_context(require=330),
            lambda: moderngl.create_standalone_context(),
            lambda: moderngl.create_context(),
        ):
            try:
                self.ctx = factory()
                break
            except Exception:
                continue
        if self.ctx is None:
            raise RuntimeError("No OpenGL 3.3 context available for ModernGL")

        self.prog = None
        self.vbo = None
        self.vao = None
        self.fbos: dict[tuple[int, int], Any] = {}
        try:
            self.prog = self.ctx.program(vertex_shader=_VERT_SRC, fragment_shader=_FRAG_SRC)
            quad = struct.pack(
                "12f",
                -1.0, -1.0,
                 1.0, -1.0,
                -1.0,  1.0,
                -1.0,  1.0,
                 1.0, -1.0,
                 1.0,  1.0,
            )
            self.vbo = self.ctx.buffer(quad)
            self.vao = self.ctx.simple_vertex_array(self.prog, self.vbo, "in_pos")
        except Exception:
            self.close()
            raise

    def _get_fbo(self, w: int, h: int):
        key = (w, h)
        fbo = self.fbos.get(key)
        if fbo is None:
            tex = self.ctx.texture((w, h), 4)
            fbo = self.ctx.framebuffer(color_attachments=[tex])
            self.fbos[key] = fbo
        return fbo

    def render_rgbx(self, game, size: tuple[int, int], overdraw: int = 1, quality: str | None = None) -> bytes:
        w = max(1, int(size[0]))
        h = max(1, int(size[1]))
        fbo = self._get_fbo(w, h)
        params = gpu_shader_params(quality=quality, overdraw=overdraw)
        u = pack_scene_uniforms(game, (w, h))

        p = self.prog
        p["u_res"].value = (float(w), float(h))
        p["u_time"].value = u["time_s"]
        p["u_steps"].value = params["steps"]
        p["u_octaves"].value = params["octaves"]
        p["u_shadows"].value = params["shadows"]
        p["u_max_lights"].value = params["max_lights"]
        p["u_vol_steps"].value = params["vol_steps"]
        p["u_game_over"].value = u["game_over"]
        p["u_player"].value = u["player"]
        p["u_rock_count"].value = u["rock_count"]
        p["u_bot_count"].value = u["bot_count"]
        p["u_bullet_count"].value = u["bullet_count"]
        p["u_particle_count"].value = u["particle_count"]
        p["u_rocks"].write(_pack_vec4_array(u["rocks"]))
        p["u_bots"].write(_pack_vec4_array(u["bots"]))
        p["u_bullets"].write(_pack_vec4_array(u["bullets"]))
        p["u_particles"].write(_pack_vec4_array(u["particles"]))

        fbo.use()
        self.ctx.viewport = (0, 0, w, h)
        self.vao.render()
        return fbo.read(components=4)

    def info(self) -> dict[str, str]:
        return {
            "vendor": str(self.ctx.info.get("GL_VENDOR", "")),
            "renderer": str(self.ctx.info.get("GL_RENDERER", "")),
            "version": str(self.ctx.info.get("GL_VERSION", "")),
            "backend": "moderngl",
        }

    def close(self):
        for fbo in self.fbos.values():
            try:
                for att in getattr(fbo, "color_attachments", ()):
                    att.release()
                fbo.release()
            except Exception:
                pass
        self.fbos.clear()
        for obj in (self.vao, self.vbo, self.prog, self.ctx):
            try:
                obj.release()
            except Exception:
                pass


_renderer: Any = None


def _gl_backend_mode() -> str:
    mode = str(os.environ.get("FYP_GL_BACKEND", "auto") or "auto").strip().lower()
    return mode if mode in ("auto", "moderngl", "wgl") else "auto"


def _create_renderer():
    mode = _gl_backend_mode()
    if mode == "moderngl":
        return _GpuRenderer()
    if mode == "wgl":
        from .gl_wgl import WglRenderer

        return WglRenderer(_VERT_SRC, _FRAG_SRC, gpu_shader_params, pack_scene_uniforms)

    mgl_err: Exception | None = None
    try:
        return _GpuRenderer()
    except Exception as exc:
        mgl_err = exc
    try:
        from .gl_wgl import WglRenderer

        return WglRenderer(_VERT_SRC, _FRAG_SRC, gpu_shader_params, pack_scene_uniforms)
    except Exception as wgl_err:
        raise RuntimeError(
            f"No OpenGL 3.3 backend available (moderngl: {mgl_err!r}; wgl: {wgl_err!r})"
        ) from wgl_err


def _get_renderer():
    global _renderer
    if _renderer is None:
        _renderer = _create_renderer()
    return _renderer


def is_available() -> bool:
    """Return True if ModernGL + an OpenGL 3.3 standalone context can be created."""
    try:
        _get_renderer()
        return True
    except Exception:
        return False


def renderer_info() -> dict[str, str]:
    """Return GL vendor/renderer/version strings for the active context."""
    return _get_renderer().info()


def render_gpu_surface(game, size, overdraw: int = 1, quality: str | None = None):
    """Render ``game`` at ``size`` using the Hybrid 2A+2B GPU shader into a Pygame Surface."""
    import pygame

    w = max(1, int(size[0]))
    h = max(1, int(size[1]))
    raw = _get_renderer().render_rgbx(game, (w, h), overdraw=overdraw, quality=quality)
    return pygame.image.frombytes(raw, (w, h), "RGBX")


def reset_renderer() -> None:
    """Release cached ModernGL FBOs, buffers, shaders, and standalone context."""
    global _renderer
    if _renderer is not None:
        _renderer.close()
        _renderer = None
