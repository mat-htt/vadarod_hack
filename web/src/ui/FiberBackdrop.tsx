// Волны Матвея (mat-htt-v01 @ 73c1787, FiberBackdrop.tsx), перекрашены строго токенами PDF: stage-deep → green-mid, green-light → green-foam.
import { useEffect, useRef } from 'react';

const vertexSource = /* glsl */
  'attribute vec4 path;' +
  'attribute vec3 ring;' +
  'attribute vec4 material;' +
  'uniform float time;' +
  'uniform float ratio;' +
  'uniform vec2 pointer;' +
  'varying vec3 surface;' +
  'varying vec2 reflection;' +
  'varying float energy;' +
  'void main() {' +
    'float x = path.x;' +
    'float wave = x * material.z + path.w + time * 0.23;' +
    'float bend = path.y + path.z * sin(wave) + material.w * x;' +
    'bend += 0.023 * sin(time * 0.65 + x * 3.2 + material.x * 2.8);' +
    'float slope = path.z * material.z * cos(wave) + material.w;' +
    'surface = normalize(vec3(-slope * ring.x, ring.x, ring.y));' +
    'float z = material.x + 0.19 * cos(wave * 0.58) + ring.z * surface.z * 1.5;' +
    'float perspective = 1.0 / (1.0 + z * 0.23);' +
    'gl_Position = vec4((x + ring.z * surface.x / ratio + pointer.x * z * 0.05) * perspective,' +
      '(bend + ring.z * surface.y + pointer.y * z * 0.09) * perspective, z * 0.34, 1.0);' +
    'reflection = vec2(x, z);' +
    'energy = material.y;' +
  '}';

const fragmentSource = /* glsl */
  'precision mediump float;' +
  'uniform float time;' +
  'varying vec3 surface;' +
  'varying vec2 reflection;' +
  'varying float energy;' +
  'void main() {' +
    'vec3 n = normalize(surface);' +
    'if (n.z > 0.06) discard;' +
    'float light = max(dot(n, normalize(vec3(-0.2, 0.6, -0.78))), 0.0);' +
    'float glint = pow(light, 19.0);' +
    'float bloom = pow(light, 3.0);' +
    'float pulse = 0.32 + 0.68 * pow(0.5 + 0.5 * sin(reflection.x * 5.2 + reflection.y * 1.8 - time * 0.45), 3.0);' +
    'vec3 body = mix(vec3(0.012, 0.114, 0.125), vec3(0.259, 0.600, 0.439), bloom);' +
    'vec3 highlight = mix(vec3(0.275, 0.718, 0.514), vec3(0.557, 0.843, 0.675), pulse);' +
    'vec3 color = body * (0.70 + 0.30 * pulse) + highlight * glint * 0.78;' +
    'gl_FragColor = vec4(color, energy * (0.54 + 0.46 * light));' +
  '}';

// Height, amplitude, phase, depth, opacity, frequency, slope and tube radius.
const fibers = [
  [.78, .13, 1.1, .59, .66, 2.1, -.16, .017],
  [.83, .107, 1.4, .72, .46, 2.0, -.17, .010],
  [.70, .12, 1.0, .63, .61, 2.1, -.16, .024],
  [.63, .085, 1.0, .84, .40, 2.45, -.13, .007],
  [.32, .16, 1.65, .25, .66, 2.45, -.16, .023],
  [.28, .15, 1.57, .39, .46, 2.46, -.15, .011],
  [.22, .155, 1.59, .46, .42, 2.5, -.18, .007],
  [-.57, .13, -1.0, .13, .57, 2.2, .22, .015],
  [-.73, .22, -1.0, -.36, .86, 2.2, .22, .029],
  [-.79, .205, -1.04, -.12, .80, 2.19, .23, .017],
  [-.87, .21, -.91, -.24, .93, 2.02, .23, .025],
  [-.96, .18, -.82, -.38, .56, 1.9, .21, .011],
  [-1.04, .20, -.95, -.49, .43, 2.14, .21, .010],
];

type Pointer = [number, number];
type DrawFrame = (time: number, pointer: Pointer) => void;

function animate(canvas: HTMLCanvasElement, draw: DrawFrame) {
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const pointer: Pointer = [0, 0];
  const target: Pointer = [0, 0];
  let animation = 0;
  let previousFrame = 0;
  let elapsed = 0;
  let visible = false;

  function tick(timestamp: number) {
    if (!previousFrame || timestamp - previousFrame >= 28) {
      elapsed += previousFrame ? Math.min((timestamp - previousFrame) / 1000, .065) : 0;
      previousFrame = timestamp;
      pointer[0] += (target[0] - pointer[0]) * .08;
      pointer[1] += (target[1] - pointer[1]) * .08;
      draw(elapsed, pointer);
    }
    animation = requestAnimationFrame(tick);
  }

  function resetPlayback() {
    cancelAnimationFrame(animation);
    previousFrame = 0;
    if (!visible) return;
    if (!document.hidden && !reduced.matches) animation = requestAnimationFrame(tick);
    else draw(elapsed, [0, 0]);
  }

  function resize() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    visible = width > 0 && height > 0;
    if (!visible) {
      resetPlayback();
      return;
    }
    const scale = Math.min(window.devicePixelRatio || 1, 1.35, 1820 / width, 1380 / height);
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    resetPlayback();
  }

  function track(event: PointerEvent) {
    if (reduced.matches || event.pointerType !== 'mouse') return;
    target[0] = event.clientX / window.innerWidth * 2 - 1;
    target[1] = 1 - event.clientY / window.innerHeight * 2;
  }

  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  window.addEventListener('pointermove', track, { passive: true });
  document.addEventListener('visibilitychange', resetPlayback);
  reduced.addEventListener('change', resetPlayback);
  resize();
  return () => {
    cancelAnimationFrame(animation);
    observer.disconnect();
    window.removeEventListener('pointermove', track);
    document.removeEventListener('visibilitychange', resetPlayback);
    reduced.removeEventListener('change', resetPlayback);
  };
}

function geometry() {
  const segments = 100;
  const sides = 18;
  const corners = [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]];
  const vertices = new Float32Array(fibers.length * segments * sides * corners.length * 11);
  let index = 0;
  for (const [base, amplitude, phase, depth, energy, frequency, slope, radius] of fibers) {
    for (let segment = 0; segment < segments; segment++) {
      for (let side = 0; side < sides; side++) {
        for (const [along, around] of corners) {
          const angle = (side + around) * Math.PI * 2 / sides;
          vertices.set([
            -1.55 + (segment + along) * 3.1 / segments, base, amplitude, phase,
            Math.cos(angle), Math.sin(angle), radius,
            depth, energy, frequency, slope,
          ], index);
          index += 11;
        }
      }
    }
  }
  return vertices;
}

function compile(gl: WebGLRenderingContext, type: number, source: string) {
  const shader = gl.createShader(type);
  if (!shader) return null;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (gl.getShaderParameter(shader, gl.COMPILE_STATUS)) return shader;
  gl.deleteShader(shader);
  return null;
}

function startRenderer(canvas: HTMLCanvasElement) {
  const gl = canvas.getContext('webgl', { alpha: true, antialias: true, premultipliedAlpha: false });
  if (!gl) return;
  const vertex = compile(gl, gl.VERTEX_SHADER, vertexSource);
  const fragment = compile(gl, gl.FRAGMENT_SHADER, fragmentSource);
  const program = gl.createProgram();
  const buffer = gl.createBuffer();
  if (!vertex || !fragment || !program || !buffer) {
    gl.deleteShader(vertex);
    gl.deleteShader(fragment);
    gl.deleteProgram(program);
    gl.deleteBuffer(buffer);
    return;
  }
  gl.attachShader(program, vertex);
  gl.attachShader(program, fragment);
  gl.linkProgram(program);
  gl.deleteShader(vertex);
  gl.deleteShader(fragment);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    gl.deleteBuffer(buffer);
    return;
  }
  const vertices = geometry();
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.STATIC_DRAW);
  for (const [name, size, offset] of [['path', 4, 0], ['ring', 3, 4], ['material', 4, 7]] as const) {
    const location = gl.getAttribLocation(program, name);
    gl.enableVertexAttribArray(location);
    gl.vertexAttribPointer(location, size, gl.FLOAT, false, 44, offset * 4);
  }
  const timeUniform = gl.getUniformLocation(program, 'time');
  const ratioUniform = gl.getUniformLocation(program, 'ratio');
  const pointerUniform = gl.getUniformLocation(program, 'pointer');
  gl.enable(gl.BLEND);
  gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  gl.clearColor(0, 0, 0, 0);

  canvas.dataset.renderer = 'webgl';
  const stop = animate(canvas, (time, pointer) => {
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform1f(ratioUniform, canvas.width / canvas.height);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform1f(timeUniform, time);
    gl.uniform2f(pointerUniform, ...pointer);
    gl.drawArrays(gl.TRIANGLES, 0, vertices.length / 11);
  });
  return () => {
    stop();
    delete canvas.dataset.renderer;
    gl.deleteProgram(program);
    gl.deleteBuffer(buffer);
  };
}

// Canvas fallback projects the same 3D paths and lights the tubes with cross-section bands.
function startCanvasRenderer(canvas: HTMLCanvasElement) {
  const context = canvas.getContext('2d');
  if (!context) return;
  canvas.dataset.renderer = 'canvas';
  const sorted = [...fibers].sort((a, b) => b[3] - a[3]);
  const bands = [
    { width: 1.6, y: 0, z: 0, opacity: .16, color: '#429970' },
    { width: 1, y: 0, z: 0, opacity: .87, color: '#031D20' },
    { width: .68, y: .12, z: -.14, opacity: .72, color: '#46B783' },
    { width: .41, y: .25, z: -.18, opacity: .80, color: '#8ED7AC' },
    { width: .12, y: .36, z: -.23, opacity: .78, color: '#4EDEBB' },
  ];
  const stop = animate(canvas, (time, pointer) => {
    const { width, height } = canvas;
    context.clearRect(0, 0, width, height);
    context.lineCap = 'round';
    const travelingLight = .52 + .16 * Math.sin(time * .39);
    for (const [base, amplitude, phase, depth, energy, frequency, slope, radius] of sorted) {
      for (const band of bands) {
        const path = new Path2D();
        for (let point = 0; point <= 68; point++) {
          const x = -1.55 + point * 3.1 / 68;
          const wave = x * frequency + phase + time * .23;
          const y = base + amplitude * Math.sin(wave) + slope * x + band.y * radius
            + .023 * Math.sin(time * .65 + x * 3.2 + depth * 2.8);
          const z = depth + .19 * Math.cos(wave * .58) + band.z * radius;
          const scale = 1 / (1 + z * .23);
          const screenX = (1 + (x + pointer[0] * z * .05) * scale) * width / 2;
          const screenY = (1 - (y + pointer[1] * z * .09) * scale) * height / 2;
          if (point === 0) path.moveTo(screenX, screenY);
          else path.lineTo(screenX, screenY);
        }
        const light = context.createLinearGradient(0, 0, width, 0);
        light.addColorStop(0, band.color + '85');
        light.addColorStop(Math.max(.02, travelingLight - .30), band.color + 'BC');
        light.addColorStop(travelingLight, band.color);
        light.addColorStop(Math.min(.98, travelingLight + .26), band.color + 'C8');
        light.addColorStop(1, band.color + '89');
        context.strokeStyle = light;
        context.lineWidth = Math.max(1, band.width * radius * height / (1 + depth * .23));
        context.globalAlpha = energy * band.opacity;
        context.stroke(path);
      }
    }
    context.globalAlpha = 1;
  });
  return () => {
    stop();
    delete canvas.dataset.renderer;
  };
}

export function FiberBackdrop() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const software = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const glCanvas = canvas.current;
    const softwareCanvas = software.current;
    if (!glCanvas || !softwareCanvas) return;
    let stop = startRenderer(glCanvas) ?? startCanvasRenderer(softwareCanvas);
    function fallBack() {
      stop?.();
      stop = startCanvasRenderer(softwareCanvas!);
    }
    glCanvas.addEventListener('webglcontextlost', fallBack);
    return () => {
      glCanvas.removeEventListener('webglcontextlost', fallBack);
      stop?.();
    };
  }, []);
  return <div className="fiber-backdrop" aria-hidden="true">
    <div className="fiber-fallback" />
    <canvas ref={canvas} className="fiber-canvas" />
    <canvas ref={software} className="fiber-canvas" />
    <div className="fiber-grid" />
  </div>;
}
