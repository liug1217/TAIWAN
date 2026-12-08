// 新台灣：開車模式（手機：方向盤、油門、煞車、D/R；電腦：鍵盤）
// 道路資料 web/<場景>/road.json 由 game/world/yuanshan/build_world.py 產生（中線、左法線、車道尺寸）。
// 車子現在是暫用的簡單方塊車，之後換成 lab/ 精細建模的車。
import * as THREE from "three";

const CAR = { len: 4.6, wid: 1.82, wheelbase: 2.75, eye: 1.18, seatLat: 0.37 };   // 台灣左駕：駕駛座在左邊
const VMAX = 50;            // 最高速 m/s（180 km/h）
const VMAX_R = 8;           // 倒車最高速
const A_ENGINE = 3.6;       // 起步加速度 m/s²
const A_BRAKE = 9.0;        // 全力煞車
const A_LAT = 8.0;          // 轉彎側向加速度上限（決定高速時方向盤最大轉角）
const WHEEL_DEG = 270;      // 手機方向盤單邊最多轉 270°

export const VIEWS = [
  { id: "driver", name: "駕駛座" },
  { id: "chase", name: "車後追蹤" },
  { id: "far", name: "遠處追蹤" },
  { id: "hood", name: "車頭" },
];

// ---------------- 道路：中線最近點 → 沿路距離 s、橫向 lat ----------------
class Road {
  constructor(d) {
    this.d = d;
    this.mid = d.mid.map(p => new THREE.Vector3(...p));
    this.left = d.left.map(p => new THREE.Vector3(...p));
    this.s = d.s;
    this.k = 0;
  }
  tangent(i) { const l = this.left[i]; return new THREE.Vector3(-l.z, 0, l.x); }   // left = 上 × 切線
  // 位置 → { i, s, lat }（從上一次的點附近找，快）
  locate(p) {
    const n = this.mid.length;
    let best = this.k, bd = Infinity;
    const lo = Math.max(0, this.k - 40), hi = Math.min(n - 2, this.k + 40);
    const scan = (a, b) => {
      for (let i = a; i <= b; i++) {
        const dx = p.x - this.mid[i].x, dz = p.z - this.mid[i].z, dd = dx * dx + dz * dz;
        if (dd < bd) { bd = dd; best = i; }
      }
    };
    scan(lo, hi);
    if (best === lo && lo > 0 || best === hi && hi < n - 2) scan(0, n - 2);   // 跳太遠：全部找一次
    this.k = best;
    let i = Math.min(best, n - 2);
    const t = this.tangent(i), dp = new THREE.Vector3().subVectors(p, this.mid[i]);
    let f = dp.dot(t) / (this.s[i + 1] - this.s[i]);
    if (f < 0 && i > 0) { i--; f = new THREE.Vector3().subVectors(p, this.mid[i]).dot(this.tangent(i)) / (this.s[i + 1] - this.s[i]); }
    f = Math.min(Math.max(f, 0), 1);
    const m = this.mid[i].clone().lerp(this.mid[i + 1], f);
    const l = this.left[i].clone().lerp(this.left[i + 1], f).normalize();
    return { i, s: this.s[i] + f * (this.s[i + 1] - this.s[i]), lat: new THREE.Vector3().subVectors(p, m).dot(l), m, l };
  }
  // 沿路距離 s、橫向 lat → 位置與切線
  at(s, lat) {
    let i = 0;
    while (i < this.s.length - 2 && this.s[i + 1] < s) i++;
    const f = Math.min(Math.max((s - this.s[i]) / (this.s[i + 1] - this.s[i]), 0), 1);
    const m = this.mid[i].clone().lerp(this.mid[i + 1], f);
    const l = this.left[i].clone().lerp(this.left[i + 1], f).normalize();
    return { p: m.addScaledVector(l, lat), t: new THREE.Vector3(-l.z, 0, l.x), l };
  }
}

// ---------------- 暫用車（方塊車） ----------------
function makeCar() {
  const g = new THREE.Group();
  const paint = new THREE.MeshStandardMaterial({ color: 0xd8d8d4, roughness: 0.35, metalness: 0.4 });
  const glass = new THREE.MeshStandardMaterial({ color: 0x14181c, roughness: 0.08, metalness: 0.2 });
  const dark = new THREE.MeshStandardMaterial({ color: 0x1a1a1a, roughness: 0.8 });
  const body = new THREE.Mesh(new THREE.BoxGeometry(CAR.wid, 0.62, CAR.len), paint);
  body.position.y = 0.62;
  const cabin = new THREE.Mesh(new THREE.BoxGeometry(CAR.wid * 0.9, 0.5, CAR.len * 0.48), glass);
  cabin.position.set(0, 1.18, -0.15);
  g.add(body, cabin);
  const lamps = new THREE.MeshStandardMaterial({ color: 0x550000, emissive: 0xaa0000, emissiveIntensity: 0.6 });
  for (const sx of [-1, 1]) {
    const tl = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.12, 0.04), lamps);
    tl.position.set(sx * 0.62, 0.78, -CAR.len / 2 - 0.01);
    g.add(tl);
  }
  g.userData.wheels = [];
  const wg = new THREE.CylinderGeometry(0.33, 0.33, 0.24, 20).rotateZ(Math.PI / 2);
  for (const [sx, sz] of [[-1, 1], [1, 1], [-1, -1], [1, -1]]) {
    const w = new THREE.Mesh(wg, dark);
    w.position.set(sx * (CAR.wid / 2 - 0.1), 0.33, sz * CAR.wheelbase / 2);
    g.add(w);
    g.userData.wheels.push(w);
  }
  return g;
}

// ---------------- 開車 ----------------
export class Drive {
  constructor({ scene, camera, roadData }) {
    this.scene = scene; this.camera = camera;
    this.road = new Road(roadData);
    this.car = makeCar();
    scene.add(this.car);
    this.view = 1;
    this.input = { throttle: 0, brake: 0, steer: 0 };   // 0..1、0..1、-1..1（+ = 左）
    this.gear = "D";
    this.camPos = new THREE.Vector3(); this.camLook = new THREE.Vector3();
    this.reset();
  }
  reset() {
    const d = this.road.d;
    // 起點：街景比對點那一側、從中線數第 2 車道中間，朝那一側的行車方向
    const side = Math.sign(d.start.lat) || d.side_a;
    const lat = side * (d.inner_sh + 1.5 * d.lane_w);
    const a = this.road.at(d.start.s, lat);
    this.pos = a.p;
    this.dir = side === d.side_a ? 1 : -1;
    this.heading = Math.atan2(a.t.x * this.dir, a.t.z * this.dir);
    this.v = 0; this.steerAngle = 0; this.gear = "D"; this.wheelSpin = 0;
    this.road.k = 0;
    this.road.locate(this.pos);
    this.snapCam = true;
  }
  kmh() { return Math.abs(this.v) * 3.6; }

  update(dt) {
    const inp = this.input;
    const v = this.v, sgn = this.gear === "R" ? -1 : 1;
    // 縱向：引擎（隨速度遞減）、煞車、風阻與滾動阻力
    let a = 0;
    const vf = v * sgn;                                     // 沿檔位方向的速度
    const vmax = this.gear === "R" ? VMAX_R : VMAX;
    a += inp.throttle * A_ENGINE * Math.max(0, 1 - vf / vmax) * sgn;
    const resist = 0.12 + 0.00045 * v * v + inp.brake * A_BRAKE;
    let nv = v + a * dt;
    const dec = resist * dt;
    nv = Math.abs(nv) <= dec ? 0 : nv - Math.sign(nv) * dec;
    this.v = nv;
    // 轉向：高速時方向盤最大轉角變小（側向加速度上限）
    const maxSteer = Math.min(0.6, Math.atan(CAR.wheelbase * A_LAT / Math.max(v * v, 1)));
    const target = inp.steer * maxSteer;
    this.steerAngle += (target - this.steerAngle) * Math.min(1, dt * 8);
    this.heading += (this.v * Math.tan(this.steerAngle) / CAR.wheelbase) * dt;
    const fwd = new THREE.Vector3(Math.sin(this.heading), 0, Math.cos(this.heading));
    const prev = this.road.locate(this.pos);
    this.pos.addScaledVector(fwd, this.v * dt);
    // 碰撞：不能穿過中央護欄、不能撞出橋外側護牆、不能開出這段路
    const d = this.road.d, r = this.road.locate(this.pos);
    const side = Math.sign(prev.lat) || 1;
    const half = CAR.wid / 2;
    // 外側護牆：每點兩側各自的偏移（車道數沿線會變）；舊資料沒有就用固定 wall_off
    const wall = d.wall_l ? (side > 0 ? d.wall_l[r.i] : d.wall_r[r.i]) : d.wall_off;
    const inner = d.barrier_half + half + 0.05, outer = wall - half - 0.05;
    let lat = r.lat * side, hit = false;
    if (lat < inner) { lat = inner; hit = true; }
    if (lat > outer) { lat = outer; hit = true; }
    if (hit) {
      this.pos.copy(r.m).addScaledVector(r.l, lat * side);
      this.v *= Math.pow(0.35, dt * 4);                     // 擦撞減速
      const t = this.road.tangent(r.i), travel = Math.sign(fwd.dot(t)) || 1;
      const th = Math.atan2(t.x * travel, t.z * travel);   // 車頭往路的方向轉回來
      let dh = th - this.heading; dh = Math.atan2(Math.sin(dh), Math.cos(dh));
      this.heading += dh * Math.min(1, dt * 3);
    }
    const s0 = this.road.s[0] + 3, s1 = this.road.s[this.road.s.length - 1] - 3;
    if (r.s < s0 || r.s > s1) {
      const a2 = this.road.at(Math.min(Math.max(r.s, s0), s1), r.lat);
      this.pos.copy(a2.p); this.v = 0;
    }
    // 車子：高度、前後傾跟著路面（road.json 的 mid y = 路面高，高架段／坡道）
    const rr = this.road.locate(this.pos);
    this.h = rr.m.y;
    const i2 = Math.min(rr.i, this.road.mid.length - 2);
    const slope = (this.road.mid[i2 + 1].y - this.road.mid[i2].y) / Math.max(this.road.s[i2 + 1] - this.road.s[i2], 1e-6);
    const travel2 = Math.sign(fwd.dot(this.road.tangent(i2))) || 1;
    this.car.position.set(this.pos.x, this.h, this.pos.z);
    this.car.rotation.set(-Math.atan(slope * travel2), this.heading, 0, "YXZ");
    this.wheelSpin += this.v * dt / 0.33;
    const w = this.car.userData.wheels;
    for (let i = 0; i < 4; i++) {
      w[i].rotation.set(this.wheelSpin, i < 2 ? this.steerAngle : 0, 0, "YXZ");
    }
    this.updateCamera(dt, fwd);
  }

  updateCamera(dt, fwd) {
    const cam = this.camera, id = VIEWS[this.view].id;
    const right = new THREE.Vector3(-fwd.z, 0, fwd.x);     // 車子右手邊
    const h = this.h || 0;                                  // 路面高（高架段）
    const base = new THREE.Vector3(this.pos.x, 0, this.pos.z);
    let pos, look, fov = 60, follow = 1;
    if (id === "driver") {
      pos = base.clone().addScaledVector(right, -CAR.seatLat).addScaledVector(fwd, 0.15).setY(h + CAR.eye);
      look = pos.clone().addScaledVector(fwd, 20).setY(h + CAR.eye - 0.25);
      fov = 70;
    } else if (id === "hood") {
      pos = base.clone().addScaledVector(fwd, CAR.len / 2 - 0.2).setY(h + 1.0);
      look = pos.clone().addScaledVector(fwd, 20).setY(h + 0.9);
      fov = 70;
    } else if (id === "chase") {
      pos = base.clone().addScaledVector(fwd, -6.5).setY(h + 2.3);
      look = base.clone().addScaledVector(fwd, 5).setY(h + 1.0);
      follow = 6;
    } else {
      pos = base.clone().addScaledVector(fwd, -15).setY(h + 6.5);
      look = base.clone().addScaledVector(fwd, 8).setY(h + 0.5);
      follow = 4;
    }
    this.car.visible = id !== "driver" && id !== "hood";
    if (this.snapCam || follow === 1) { this.camPos.copy(pos); this.camLook.copy(look); this.snapCam = false; }
    else {
      const k = 1 - Math.exp(-dt * follow);
      this.camPos.lerp(pos, k); this.camLook.lerp(look, k);
    }
    cam.position.copy(this.camPos);
    cam.lookAt(this.camLook);
    if (cam.fov !== fov) { cam.fov = fov; cam.updateProjectionMatrix(); }
  }
  nextView() { this.view = (this.view + 1) % VIEWS.length; this.snapCam = true; return VIEWS[this.view]; }
  setView(i) { this.view = i; this.snapCam = true; }
}

// ---------------- 輸入：鍵盤＋觸控（方向盤、踏板、檔位） ----------------
export function bindControls(drive, ui) {
  const keys = new Set();
  const k = { up: false, down: false, left: false, right: false };
  const touch = { throttle: 0, brake: 0, wheel: 0, wheelHeld: false, thrHeld: false, brkHeld: false };
  let reverseTimer = 0;
  addEventListener("keydown", e => {
    if (e.repeat) return;
    const c = e.code;
    keys.add(c);
    if (c === "KeyC" || c === "KeyV") ui.onView(drive.nextView());
    if (c === "KeyF") ui.toggleFullscreen();
    if (c === "KeyR") drive.reset();
    if (c === "KeyG") { drive.gear = drive.gear === "D" ? "R" : "D"; }
    if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space"].includes(c)) e.preventDefault();
  });
  addEventListener("keyup", e => keys.delete(e.code));
  addEventListener("blur", () => keys.clear());

  // 方向盤：拖著轉，放開自己回正
  const wheel = ui.wheel;
  let lastAng = null, wheelId = null;
  const angOf = e => { const r = wheel.getBoundingClientRect(); return Math.atan2(e.clientY - (r.top + r.height / 2), e.clientX - (r.left + r.width / 2)); };
  wheel.addEventListener("pointerdown", e => { wheelId = e.pointerId; try { wheel.setPointerCapture(e.pointerId); } catch {} lastAng = angOf(e); touch.wheelHeld = true; e.preventDefault(); });
  wheel.addEventListener("pointermove", e => {
    if (e.pointerId !== wheelId) return;
    const a = angOf(e); let d = a - lastAng; d = Math.atan2(Math.sin(d), Math.cos(d)); lastAng = a;
    touch.wheel = Math.max(-WHEEL_DEG, Math.min(WHEEL_DEG, touch.wheel + d * 180 / Math.PI));
  });
  const wheelUp = e => { if (e.pointerId === wheelId) { wheelId = null; touch.wheelHeld = false; } };
  wheel.addEventListener("pointerup", wheelUp); wheel.addEventListener("pointercancel", wheelUp);
  // 踏板：按住＝踩下（踩深淺依手指在踏板上的高度，越上面越深）
  const pedal = (el, key) => {
    let id = null;
    const depth = e => { const r = el.getBoundingClientRect(); return Math.min(1, Math.max(0.35, 1 - (e.clientY - r.top) / r.height + 0.35)); };
    el.addEventListener("pointerdown", e => { id = e.pointerId; try { el.setPointerCapture(id); } catch {} touch[key] = depth(e); el.classList.add("on"); e.preventDefault(); });
    el.addEventListener("pointermove", e => { if (e.pointerId === id) touch[key] = depth(e); });
    const up = e => { if (e.pointerId === id) { id = null; touch[key] = 0; el.classList.remove("on"); } };
    el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
  };
  pedal(ui.throttle, "throttle"); pedal(ui.brake, "brake");
  ui.gear.addEventListener("click", () => { if (drive.kmh() < 3) drive.gear = drive.gear === "D" ? "R" : "D"; });

  let kSteer = 0;
  return function poll(dt) {
    const up = keys.has("KeyW") || keys.has("ArrowUp");
    const down = keys.has("KeyS") || keys.has("ArrowDown") || keys.has("Space");
    const left = keys.has("KeyA") || keys.has("ArrowLeft");
    const right = keys.has("KeyD") || keys.has("ArrowRight");
    // 鍵盤：方向慢慢轉、放開回正（不會一按就打死）
    const ks = (left ? 1 : 0) - (right ? 1 : 0);
    if (ks) kSteer += (ks - kSteer) * Math.min(1, dt * 3);
    else kSteer += (0 - kSteer) * Math.min(1, dt * 6);
    if (!touch.wheelHeld && Math.abs(touch.wheel) > 0) {            // 方向盤放開回正
      const back = 540 * dt;
      touch.wheel = Math.abs(touch.wheel) <= back ? 0 : touch.wheel - Math.sign(touch.wheel) * back;
    }
    // 鍵盤倒車：停住後按住後退 0.4 秒 → 切 R；在 R 檔按前進 → 煞車，停住切回 D
    let thr = Math.max(touch.throttle, 0), brk = Math.max(touch.brake, 0);
    if (drive.gear === "D") {
      if (up) thr = 1;
      if (down) { brk = 1; if (drive.kmh() < 0.5) { reverseTimer += dt; if (reverseTimer > 0.4) drive.gear = "R"; } } else reverseTimer = 0;
    } else {
      if (down) thr = 1;
      if (up) { brk = 1; if (drive.kmh() < 0.5) { reverseTimer += dt; if (reverseTimer > 0.4) drive.gear = "D"; } } else if (!down) reverseTimer = 0;
    }
    drive.input.throttle = thr;
    drive.input.brake = brk;
    drive.input.steer = Math.max(-1, Math.min(1, kSteer - touch.wheel / WHEEL_DEG));   // 方向盤往右轉 = 往右
    ui.wheelImg.style.transform = `rotate(${(-drive.input.steer) * WHEEL_DEG}deg)`;
  };
}
