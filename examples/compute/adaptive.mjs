// Global 3x3 error test and 3x3 dilation as in Film::adapt. Resolve the
// decision on the host between doubling passes: neighbours can live in a
// different GPU page. Never trace a second, disjoint prefix at a stopped pixel.
export class Adaptive {
  constructor(width, spp, stride, packet, height = width, slices = 1) {
    if (packet.length < 72*4) throw Error('Short adaptive header');
    this.noise = packet.readFloatLE(68*4);
    this.edge = packet.readUInt32LE(69*4);
    this.exposure = packet.readFloatLE(27*4);
    if (!(this.noise > 0 && this.noise <= 1) || this.edge > spp)
      throw Error('Invalid adaptive threshold or edge_samples exceeds spp');
    this.edge = Math.ceil(this.edge / slices);
    this.width = width;
    this.step = stride/4;
    const pixels = width*height;
    this.counts = new Uint32Array(pixels);
    this.light = new Float32Array(pixels);
    this.variance = new Float32Array(pixels);
    this.noisy = new Uint8Array(pixels);
    this.samples = 0;
  }

  extend(data, done) {
    const { width, counts, light, variance, noisy, step, exposure } = this;
    const radiance = new Float32Array(data.buffer, data.byteOffset, data.byteLength/4);
    for (let i = 0; i < counts.length; i++) {
      const j = step*i;
      const n = counts[i] || done;
      const y = light[i] =
        (.2126*radiance[j]+.7152*radiance[j+1]+.0722*radiance[j+2])/n;
      variance[i] = Math.max(0,Math.abs(radiance[j+3])/n-y*y)/Math.max(n-1,1);
    }
    for (let i = 0; i < counts.length; i++) {
      const x = i%width;
      let error = 0, sum = 0, low = Infinity, high = 0, n = 0;
      for (let j = i >= width ? i-width : i; j <= Math.min(counts.length-1,i+width); j += width) {
        for (let k = x ? j-1 : j; k <= (x+1 < width ? j+1 : j); k++) {
          error += variance[k];
          sum += light[k];
          low = Math.min(low,light[k]);
          high = Math.max(high,light[k]);
          n++;
        }
      }
      const root = Math.sqrt(sum/n*exposure+.001);
      noisy[i] = Number((done < this.edge && (high-low)*exposure > .08*root) ||
                        Math.sqrt(error/n)*exposure > this.noise*root);
    }
    let more = false;
    for (let i = 0; i < counts.length; i++) {
      if (counts[i]) continue;
      const x = i%width;
      let active = 0;
      for (let j = i >= width ? i-width : i; !active && j <= Math.min(counts.length-1,i+width); j += width)
        for (let k = x ? j-1 : j; k <= (x+1 < width ? j+1 : j); k++)
          active |= noisy[k];
      if (active) more = true;
      else {
        counts[i] = done;
        // The second moment is non-negative. The sign bit, even on a black
        // pixel (-0), is a stop flag for WGSL and is removed before output.
        radiance[step*i+3] = -Math.abs(radiance[step*i+3]);
      }
    }
    return more;
  }

  finish(data, spp) {
    const radiance = new Float32Array(data.buffer, data.byteOffset, data.byteLength/4);
    for (let i = 0; i < this.counts.length; ++i) {
      const j = i*this.step+3;
      radiance[j] = Math.abs(radiance[j]);
      if (!this.counts[i]) this.counts[i] = spp;
      this.samples += this.counts[i];
    }
    return Buffer.from(this.counts.buffer);
  }
}

// Match Film::mergePose: equal exposure time even when different shutter
// intervals stopped at different sample counts. Resolve only on the last pose.
export class Exposure {
  constructor(pixels, stride) {
    this.means = new Float32Array(pixels*stride/4);
    this.counts = new Uint32Array(pixels);
    this.samples = 0;
  }

  add(data, adaptive, slices, last) {
    const src = new Float32Array(data.buffer, data.byteOffset, data.byteLength/4);
    this.samples += adaptive.samples;
    for (let i = 0, j = 0; i < this.counts.length; i++) {
      const n = adaptive.counts[i];
      const all = this.counts[i] += n;
      const scale = Math.fround(all/slices);
      for (let c = 0; c < adaptive.step; ++c, ++j) {
        this.means[j] += Math.fround(src[j]/n);
        if (last) src[j] = this.means[j]*scale;
      }
    }
    return last ? Buffer.from(this.counts.buffer) : null;
  }
}
