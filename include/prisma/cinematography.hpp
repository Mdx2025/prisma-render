#pragma once
#include "math.hpp"
#include <stdexcept>
#include <string_view>

namespace prisma::cine {
// Perspective lens with a shifted film plane. x,y and project() are in
// units of sensor width about the image centre, with positive y down.
struct Lens {
  V eye, right, down, forward;
  float width, distance, shift = 0, focus = 1, aperture = 0;
  Ray ray(float x, float y) const {
    return {eye, unit(forward * distance + right * (x * width) + down * (y * width + shift))};
  }
  V project(V point) const {
    V d = point - eye;
    float z = dot(d, forward);
    if (abs(z) < eps)
      return {0, 0, z};
    return {dot(d, right) * distance / (z * width), (dot(d, down) * distance / z - shift) / width,
            z};
  }
  float defocus(V point) const {
    float z = max(eps, dot(point - eye, forward));
    return sat(aperture * abs(1 - focus / z));
  }
  static Lens look(V eye, V target, V up, float width, float roll = 0) {
    V f = unit(target - eye), r = unit(cross(f, up)), d = cross(f, r);
    if (length(r) < .99f || width <= 0)
      throw std::invalid_argument("invalid camera");
    float distance = length(target - eye);
    return {eye,
            r * cosf(roll) + d * sinf(roll),
            d * cosf(roll) - r * sinf(roll),
            f,
            width,
            distance,
            0,
            distance,
            0};
  }
};

struct Shot {
  std::string_view type;
  float azimuth = .42f, elevation = 0, distance = 3.83f, span = 1.326f;
  float targetX = .11f, targetY = .545f, eyeY = .139f, aperture = 2.5f;
  float travel = 1, ramp = .38f;
  bool macro() const {
    return type == "macro_label" || type == "macro_glass" || type == "macro_sweep";
  }
  float phase(float t) const { return mix(sat(t), smooth(-.14f, 1.16f, t), ramp); }
  Lens view(float t, float height, V base, V delayedBase) const {
    float f = phase(t), a = azimuth, frame = span, r = distance, offset = eyeY;
    V target = V(targetX, targetY, 0) * height;
    if (type == "orbital")
      a += (f - .5f) * travel;
    else if (type == "hero_reveal") {
      a += (1 - f) * travel * .46f;
      frame *= 1 - .45f * travel * (1 - f);
      target.y += .18f * height * (1 - f) * travel;
    } else if (type == "dolly_in" || type == "speed_ramp") {
      float z = type == "speed_ramp" ? smooth(.16f, .87f, f) : f;
      // Fixed focal length, varying camera distance.
      float ratio = 1 + .46f * (1 - z) * travel;
      r *= ratio;
      frame *= ratio;
    } else if (type == "tracking")
      target += delayedBase * travel;
    else if (type == "impact")
      offset = 0;
    else if (type == "fixed")
      offset = targetY;
    else if (type != "low_angle" && type != "low_angle_impact" && type != "rack_focus" &&
             type != "fixed")
      throw std::invalid_argument("unknown shot");
    V radial(sinf(a) * cosf(elevation), sinf(elevation), cosf(a) * cosf(elevation));
    V aim(target.x, height * offset, target.z);
    if (type == "tracking")
      aim.y += delayedBase.y * travel;
    auto lens = Lens::look(aim + radial * (r * height), aim, V(0, 1, 0), frame * height);
    lens.shift = dot(target - aim, lens.down);
    lens.focus = dot(base - lens.eye, lens.forward) - height * .16f;
    lens.aperture = aperture;
    if (type == "rack_focus") {
      lens.focus += height * mix(-.46f, .15f, ease(.16f, .78f, f));
      lens.aperture *= 3.4f;
    }
    return lens;
  }
};

struct LightRig {
  std::string_view movement = "orbital";
  float start = -.91f, end = 1, temperature = 4800, intensity = 1, softness = .55f, fill = .24f;
  V key(float phase, float cameraAngle) const {
    float t = ease(0, 1, phase);
    float a = movement == "fixed" ? start : mix(start, end, t);
    if (movement == "sweep") {
      // The source crosses a straight rail in front of the scene.
      return unit(
          V(mix(sinf(start), sinf(end), t), .38f, max(.18f, .5f * (cosf(start) + cosf(end)))));
    }
    if (movement == "camera")
      a += cameraAngle;
    if (movement == "backlight")
      a += pi;
    return unit(V(sinf(a), .52f - (movement == "fixed" ? 0 : .35f * sinf(t * tau)), cosf(a)));
  }
  V balance() const {
    float warm = (6500 - temperature) / 5000;
    return V(1 + .22f * warm, 1 + .015f * warm, 1 - .31f * warm) * intensity;
  }
  // Two broad panels and a narrow strip reflected by a curved surface.
  float reflection(V reflected, V key) const {
    V secondary = unit(V(-key.z, .24f, key.x));
    float lobe = bell((1 - dot(reflected, key)) / (.014f + .48f * softness));
    float strip = bell(dot(reflected, secondary) / (.014f + .055f * softness));
    return lobe + strip * sat(dot(reflected, key)) +
           .5f * fill * bell((1 - dot(reflected, secondary)) / .38f);
  }
};
} // namespace prisma::cine
