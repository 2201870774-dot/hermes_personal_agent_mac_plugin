import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm';
import { VRMAnimationLoaderPlugin, createVRMAnimationClip } from '@pixiv/three-vrm-animation';
import { lipSyncPlayer } from '../audio/lipSyncPlayer';

function base64ToArrayBuffer(b64) {
  const bin = atob(b64);
  const len = bin.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

function getMetric(metrics, key, fallback = 50) {
  const found = (metrics || []).find((m) => m.key === key);
  return found ? Number(found.value) : fallback;
}

function computeFullBodyBounds(vrm) {
  vrm.scene.updateMatrixWorld(true);
  vrm.scene.traverse((obj) => {
    if (obj.isSkinnedMesh) {
      obj.frustumCulled = false;
      if (obj.skeleton) {
        obj.skeleton.update();
        if (typeof obj.computeBoundingBox === 'function') {
          obj.computeBoundingBox();
        }
      }
    }
  });

  const box = new THREE.Box3().setFromObject(vrm.scene);
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);

  // Cross-check against humanoid world bone positions to handle VRMs with un-baked root/Z-up transforms
  const headNode = vrm.humanoid?.getNormalizedBoneNode('head');
  if (headNode) {
    const headPos = new THREE.Vector3();
    headNode.getWorldPosition(headPos);

    let footY = null;
    for (const boneName of ['leftToes', 'rightToes', 'leftFoot', 'rightFoot']) {
      const node = vrm.humanoid?.getNormalizedBoneNode(boneName);
      if (!node) continue;
      const pos = new THREE.Vector3();
      node.getWorldPosition(pos);
      footY = footY === null ? pos.y : Math.min(footY, pos.y);
    }

    const estMinY = footY !== null ? Math.max(0, footY - 0.08) : 0;
    const boneSpan = Math.max(0.6, headPos.y - estMinY);
    const estMaxY = headPos.y + Math.max(0.18, boneSpan * 0.18);
    const estH = estMaxY - estMinY;

    if (!Number.isFinite(size.y) || box.max.y < headPos.y + 0.08 || size.y < estH * 0.85) {
      const hipsNode = vrm.humanoid?.getNormalizedBoneNode('hips');
      const hipsPos = new THREE.Vector3();
      if (hipsNode) hipsNode.getWorldPosition(hipsPos);
      return {
        minY: estMinY,
        modelH: Math.max(0.8, estH),
        centerX: hipsNode ? hipsPos.x : (Number.isFinite(center.x) ? center.x : 0),
        centerY: (estMinY + estMaxY) * 0.5,
        centerZ: hipsNode ? hipsPos.z : (Number.isFinite(center.z) ? center.z : 0),
      };
    }
  }

  return {
    minY: Number.isFinite(box.min.y) ? box.min.y : 0,
    modelH: Math.max(0.8, Number.isFinite(size.y) ? size.y : 1.5),
    centerX: Number.isFinite(center.x) ? center.x : 0,
    centerY: Number.isFinite(center.y) ? center.y : 0.75,
    centerZ: Number.isFinite(center.z) ? center.z : 0,
  };
}

function createContactShadow() {
  const canvas = document.createElement('canvas');
  canvas.width = 128;
  canvas.height = 128;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createRadialGradient(64, 64, 8, 64, 64, 60);
  grad.addColorStop(0, 'rgba(0, 0, 0, 0.34)');
  grad.addColorStop(0.55, 'rgba(0, 0, 0, 0.14)');
  grad.addColorStop(1, 'rgba(0, 0, 0, 0.0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(canvas);
  const mat = new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false });
  const mesh = new THREE.Mesh(new THREE.CircleGeometry(0.42, 32), mat);
  mesh.rotation.x = -Math.PI / 2;
  return mesh;
}

/**
 * VrmStageCanvas (F5-5 Full-Body Live3D + VRMA AnimationMixer + 20%–150% Zoom + Anti-Clipping)
 * - Always frames full body via Box3 with 18% overscan + soft ground contact shadow
 * - Stepless zoom 20%..150% (100% reset) + optional drag-to-orbit in dashboard studio preview
 * - Supports hot-loaded .vrma clips via @pixiv/three-vrm-animation with CrossFade
 * - 3-layer anti-clipping: hips root-motion clamp + dynamic camera pullback + overscan margin
 */
export default function VrmStageCanvas({
  vrmBase64,
  vrmaBase64 = '',
  metrics,
  fpsCap = 30,
  speaking = false,
  theme = 'dark',
  zoomPct = 100,
  onZoomChange,
  orbitable = false,
  onPoke,
}) {
  const hostRef = useRef(null);
  const metricsRef = useRef(metrics);
  const speakingRef = useRef(speaking);
  const fpsRef = useRef(fpsCap);
  const zoomRef = useRef(zoomPct);
  const onZoomRef = useRef(onZoomChange);
  const onPokeRef = useRef(onPoke);
  const vrmRef = useRef(null);
  const mixerRef = useRef(null);
  const currentActionRef = useRef(null);
  const [status, setStatus] = useState('loading');

  metricsRef.current = metrics;
  speakingRef.current = speaking;
  fpsRef.current = fpsCap;
  zoomRef.current = Math.max(20, Math.min(150, Number(zoomPct) || 100));
  onZoomRef.current = onZoomChange;
  onPokeRef.current = onPoke;

  // Hot-load .vrma animation clip into active VRM's AnimationMixer with smooth CrossFade
  useEffect(() => {
    const vrm = vrmRef.current;
    const mixer = mixerRef.current;
    if (!vrm || !mixer) return;
    if (!vrmaBase64) {
      if (currentActionRef.current) {
        currentActionRef.current.fadeOut(0.3);
        currentActionRef.current = null;
      }
      return;
    }
    let cancelled = false;
    const loader = new GLTFLoader();
    loader.register((parser) => new VRMAnimationLoaderPlugin(parser));
    try {
      loader.parse(
        base64ToArrayBuffer(vrmaBase64),
        '',
        (gltf) => {
          if (cancelled) return;
          const vrmAnim = gltf.userData?.vrmAnimations?.[0];
          if (!vrmAnim) return;
          const clip = createVRMAnimationClip(vrmAnim, vrm);
          const nextAction = mixer.clipAction(clip);
          nextAction.reset().play();
          if (currentActionRef.current && currentActionRef.current !== nextAction) {
            currentActionRef.current.crossFadeTo(nextAction, 0.35, false);
          }
          currentActionRef.current = nextAction;
        },
        () => {}
      );
    } catch {}
    return () => {
      cancelled = true;
    };
  }, [vrmaBase64, status]);

  useEffect(() => {
    const container = hostRef.current;
    if (!container || !vrmBase64) return;

    let disposed = false;
    let rafId = 0;
    let vrm = null;
    let renderer = null;
    let mixer = null;

    try {
      const width = container.clientWidth || 360;
      const height = container.clientHeight || 640;

      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(width, height);
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      container.replaceChildren(renderer.domElement);

      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(28, width / height, 0.1, 30);
      camera.position.set(0, 0.9, 3.6);

      const keyLight = new THREE.DirectionalLight(0xffffff, 1.35);
      keyLight.position.set(1.4, 2.5, 2.6);
      scene.add(keyLight);

      const fillLight = new THREE.HemisphereLight(0xeef6ff, 0x2a3038, 1.0);
      scene.add(fillLight);

      const shadowMesh = createContactShadow();
      scene.add(shadowMesh);

      const lookTarget = new THREE.Object3D();
      lookTarget.position.set(0, 1.4, 2.4);
      scene.add(lookTarget);

      let mouseX = 0;
      let mouseY = 0;
      let baseDist = 3.6;
      let targetY = 0.85;
      let dynamicOverscan = 1.0;
      let orbitYaw = 0;
      let hipsRest = null;
      let pokeTimer = 0;
      let pokeZone = 'head';

      const raycaster = new THREE.Raycaster();
      const pointerDownPos = { x: 0, y: 0, down: false };

      const onMouseMove = (ev) => {
        mouseX = (ev.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
        mouseY = (ev.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
        if (orbitable && pointerDownPos.down) {
          orbitYaw += ev.movementX * 0.012;
        }
      };

      const onWheel = (ev) => {
        ev.preventDefault();
        const delta = ev.deltaY > 0 ? -5 : 5;
        const next = Math.max(20, Math.min(150, Math.round(zoomRef.current + delta)));
        zoomRef.current = next;
        onZoomRef.current?.(next);
      };

      const onPointerDown = (ev) => {
        pointerDownPos.x = ev.clientX;
        pointerDownPos.y = ev.clientY;
        pointerDownPos.down = true;
      };

      const onPointerUp = (ev) => {
        pointerDownPos.down = false;
        if (!vrm) return;
        const moveDist = Math.hypot(ev.clientX - pointerDownPos.x, ev.clientY - pointerDownPos.y);
        if (moveDist > 6) return;
        const rect = renderer.domElement.getBoundingClientRect();
        const ndc = new THREE.Vector2(
          ((ev.clientX - rect.left) / rect.width) * 2 - 1,
          -((ev.clientY - rect.top) / rect.height) * 2 + 1
        );
        raycaster.setFromCamera(ndc, camera);
        const hits = raycaster.intersectObject(vrm.scene, true);
        if (!hits.length) return;
        const hitY = hits[0].point.y;
        const headNode = vrm.humanoid?.getNormalizedBoneNode('head');
        const headPos = new THREE.Vector3();
        if (headNode) headNode.getWorldPosition(headPos);
        pokeZone = headNode && hitY >= headPos.y - 0.09 ? 'head' : 'body';
        pokeTimer = 1.8;
        onPokeRef.current?.(pokeZone);
      };

      window.addEventListener('pointermove', onMouseMove, { passive: true });
      renderer.domElement.addEventListener('wheel', onWheel, { passive: false });
      renderer.domElement.addEventListener('pointerdown', onPointerDown);
      renderer.domElement.addEventListener('pointerup', onPointerUp);

      const loader = new GLTFLoader();
      loader.register((parser) => new VRMLoaderPlugin(parser));

      loader.parse(
        base64ToArrayBuffer(vrmBase64),
        '',
        (gltf) => {
          if (disposed) return;
          const loaded = gltf.userData.vrm;
          if (!loaded) {
            setStatus('error');
            return;
          }
          VRMUtils.removeUnnecessaryVertices(gltf.scene);
          VRMUtils.removeUnnecessaryJoints(gltf.scene);
          if (loaded.meta?.metaVersion === '0') {
            VRMUtils.rotateVRM0(loaded);
          }
          vrm = loaded;
          vrmRef.current = vrm;
          mixer = new THREE.AnimationMixer(vrm.scene);
          mixerRef.current = mixer;
          scene.add(vrm.scene);

          // Relaxed natural standing rest pose before measuring Box3
          const lArm = vrm.humanoid?.getNormalizedBoneNode('leftUpperArm');
          const rArm = vrm.humanoid?.getNormalizedBoneNode('rightUpperArm');
          if (lArm) lArm.rotation.z = 1.18;
          if (rArm) rArm.rotation.z = -1.18;
          vrm.update(0.016);

          // Full-body Box3 + humanoid-validated auto-framing with ~18% overscan margin
          const bounds = computeFullBodyBounds(vrm);
          const modelH = bounds.modelH;
          const fovRad = THREE.MathUtils.degToRad(camera.fov);
          baseDist = (modelH * 0.62) / Math.tan(fovRad / 2);
          targetY = bounds.centerY + modelH * 0.02;

          shadowMesh.position.set(bounds.centerX, bounds.minY + 0.005, bounds.centerZ);
          const hips = vrm.humanoid?.getNormalizedBoneNode('hips');
          if (hips) hipsRest = hips.position.clone();

          camera.position.set(0, targetY, baseDist);
          camera.lookAt(0, targetY, 0);
          if (vrm.lookAt) vrm.lookAt.target = lookTarget;

          setStatus('ready');
        },
        () => {
          if (!disposed) setStatus('error');
        }
      );

      let lastRender = 0;
      let elapsed = 0;
      let nextBlink = 2.6;
      let blinkTimer = -1;
      const tmpVec = new THREE.Vector3();

      const animate = (nowMs) => {
        if (disposed) return;
        rafId = requestAnimationFrame(animate);
        if (document.hidden) return;

        const minInterval = 1000 / Math.max(15, fpsRef.current || 30);
        if (nowMs - lastRender < minInterval) return;
        const dt = Math.min(0.1, (nowMs - (lastRender || nowMs)) / 1000);
        lastRender = nowMs;
        elapsed += dt;

        if (vrm) {
          const m = metricsRef.current;
          const warm = getMetric(m, 'warm', 75) / 100;
          const active = getMetric(m, 'active', 55) / 100;
          const sharing = getMetric(m, 'sharing', 60) / 100;
          const sleepy = getMetric(m, 'sleepy', 15) / 100;
          const stubborn = getMetric(m, 'stubborn', 20) / 100;
          const down = getMetric(m, 'down', 10) / 100;
          const anxious = getMetric(m, 'anxious', 15) / 100;
          const irked = getMetric(m, 'irked', 8) / 100;
          const indulgent = getMetric(m, 'indulgent', 22) / 100;

          if (orbitable) {
            vrm.scene.rotation.y += (orbitYaw - vrm.scene.rotation.y) * Math.min(1, dt * 8);
          }

          if (mixer && currentActionRef.current) {
            mixer.update(dt);
          } else {
            // Rich procedural full-body standing motion when no external .vrma is playing
            const breathSpeed = 1.55 - sleepy * 0.55;
            const swayAmp = 0.018 + indulgent * 0.025 + sharing * 0.012;
            const hips = vrm.humanoid?.getNormalizedBoneNode('hips');
            if (hips && hipsRest) {
              hips.position.x = hipsRest.x + Math.sin(elapsed * 0.65) * swayAmp;
              hips.rotation.z = Math.sin(elapsed * 0.65) * 0.022;
            }
            const chest = vrm.humanoid?.getNormalizedBoneNode('chest') || vrm.humanoid?.getNormalizedBoneNode('spine');
            if (chest) {
              chest.rotation.x = Math.sin(elapsed * breathSpeed) * 0.028 + stubborn * 0.045;
              chest.rotation.z = Math.sin(elapsed * 0.72) * (0.016 + indulgent * 0.022);
            }
            const lArm = vrm.humanoid?.getNormalizedBoneNode('leftUpperArm');
            const rArm = vrm.humanoid?.getNormalizedBoneNode('rightUpperArm');
            const armWave = Math.sin(elapsed * 1.15) * (0.03 + active * 0.03);
            if (lArm) {
              lArm.rotation.z = 1.18 - sleepy * 0.06 + armWave;
              lArm.rotation.x = Math.sin(elapsed * 0.9) * 0.04;
            }
            if (rArm) {
              rArm.rotation.z = -1.18 + sleepy * 0.06 - armWave;
              rArm.rotation.x = -Math.sin(elapsed * 0.9) * 0.04;
            }
          }

          // Anti-Clipping Layer 1: Clamp horizontal hips root motion so wide .vrma never walks off canvas
          const hipsNode = vrm.humanoid?.getNormalizedBoneNode('hips');
          if (hipsNode && hipsRest) {
            hipsNode.position.x = THREE.MathUtils.clamp(hipsNode.position.x, hipsRest.x - 0.16, hipsRest.x + 0.16);
            hipsNode.position.z = THREE.MathUtils.clamp(hipsNode.position.z, hipsRest.z - 0.16, hipsRest.z + 0.16);
          }

          // Gentle head gaze follow + poke micro-impulse
          if (pokeTimer > 0) pokeTimer = Math.max(0, pokeTimer - dt);
          const pokePulse = pokeTimer > 0 ? Math.sin((pokeTimer / 1.8) * Math.PI) : 0;
          const head = vrm.humanoid?.getNormalizedBoneNode('head');
          if (head && !currentActionRef.current) {
            const pokeTilt = pokePulse * (pokeZone === 'head' ? 0.14 : -0.09);
            const targetYaw = THREE.MathUtils.clamp(mouseX * 0.24 - irked * 0.12, -0.26, 0.26);
            const targetPitch = THREE.MathUtils.clamp(-mouseY * 0.14 - sleepy * 0.08 + pokePulse * 0.06, -0.2, 0.22);
            head.rotation.y += (targetYaw - head.rotation.y) * Math.min(1, dt * 4);
            head.rotation.x += (targetPitch - head.rotation.x) * Math.min(1, dt * 4);
            head.rotation.z += (pokeTilt - head.rotation.z) * Math.min(1, dt * 6);
          }
          lookTarget.position.x = mouseX * 0.8;
          lookTarget.position.y = targetY + 0.45 - mouseY * 0.4;

          // Randomized blinking + sleepy eyelid droop
          nextBlink -= dt;
          if (nextBlink <= 0 && blinkTimer < 0) {
            blinkTimer = 0;
            nextBlink = 2.8 + Math.random() * 3.4;
          }
          let blinkWeight = sleepy * 0.28;
          if (blinkTimer >= 0) {
            blinkTimer += dt;
            const dur = 0.18;
            if (blinkTimer < dur) {
              blinkWeight = Math.max(blinkWeight, Math.sin((blinkTimer / dur) * Math.PI));
            } else {
              blinkTimer = -1;
            }
          }

          // 12-dim BlendShape mapping + real Web Audio dual-band lip-sync
          const em = vrm.expressionManager;
          if (em) {
            const happyW = Math.min(0.75, Math.max(0, (warm * 0.45 + sharing * 0.3 + active * 0.25 - down * 0.4 - irked * 0.35) * 0.75 + (pokeZone === 'head' ? pokePulse * 0.35 : 0)));
            const sadW = Math.min(0.45, Math.max(0, down * 0.45 + anxious * 0.2));
            const angryW = Math.min(0.3, Math.max(0, irked * 0.35 + (pokeZone === 'body' && irked > 0.2 ? pokePulse * 0.18 : 0)));
            const relaxedW = Math.min(0.55, Math.max(0, indulgent * 0.45 + sleepy * 0.2 + pokePulse * 0.15));
            em.setValue('happy', happyW);
            em.setValue('sad', sadW);
            em.setValue('angry', angryW);
            em.setValue('relaxed', relaxedW);
            em.setValue('blink', Math.min(1, blinkWeight));

            const lipSample = lipSyncPlayer.sample();
            if (lipSample.active || lipSample.volume > 0.02) {
              const openY = lipSample.volume > 0.03 ? Math.min(0.95, lipSample.volume * 2.8) : 0;
              const form = lipSample.volume > 0.03 ? Math.min(0.85, lipSample.freq * 1.9) : 0;
              em.setValue('aa', openY * (1 - form * 0.35));
              em.setValue('ih', openY * form * 0.65);
              em.setValue('ou', openY * (1 - form) * 0.45);
            } else {
              const lip = speakingRef.current ? Math.abs(Math.sin(elapsed * 9)) * 0.22 : 0;
              em.setValue('aa', lip);
              em.setValue('ih', 0);
              em.setValue('ou', lip * 0.3);
            }
          }

          vrm.update(dt);

          // Anti-Clipping Layer 2: Dynamic camera pullback if extremities approach viewport border
          let needPullback = 1.0;
          for (const boneName of ['head', 'leftHand', 'rightHand']) {
            const node = vrm.humanoid?.getNormalizedBoneNode(boneName);
            if (!node) continue;
            node.getWorldPosition(tmpVec).project(camera);
            const edge = Math.max(Math.abs(tmpVec.x), Math.abs(tmpVec.y));
            if (edge > 0.86) {
              needPullback = Math.max(needPullback, Math.min(1.45, edge / 0.82));
            }
          }
          dynamicOverscan += (needPullback - dynamicOverscan) * Math.min(1, dt * 3.5);
          const targetZ = (baseDist / (zoomRef.current / 100)) * dynamicOverscan;
          camera.position.z += (targetZ - camera.position.z) * Math.min(1, dt * 8);
          camera.position.y = targetY;
          camera.lookAt(0, targetY, 0);
        }

        renderer.render(scene, camera);
      };

      rafId = requestAnimationFrame(animate);

      const onResize = () => {
        if (!container || !renderer) return;
        const w = container.clientWidth || 360;
        const h = container.clientHeight || 640;
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        renderer.setSize(w, h);
      };
      window.addEventListener('resize', onResize);

      return () => {
        disposed = true;
        cancelAnimationFrame(rafId);
        window.removeEventListener('pointermove', onMouseMove);
        renderer?.domElement?.removeEventListener('wheel', onWheel);
        renderer?.domElement?.removeEventListener('pointerdown', onPointerDown);
        renderer?.domElement?.removeEventListener('pointerup', onPointerUp);
        window.removeEventListener('resize', onResize);
        vrmRef.current = null;
        mixerRef.current = null;
        currentActionRef.current = null;
        if (vrm) VRMUtils.deepDispose(vrm.scene);
        renderer?.dispose();
      };
    } catch {
      setStatus('error');
    }
  }, [vrmBase64, theme, orbitable]);

  return (
    <div className="relative w-full h-full">
      <div ref={hostRef} className="w-full h-full" />
      {status === 'loading' && (
        <div className="absolute inset-0 flex items-center justify-center text-[11px] text-zinc-400">
          正在加载全身 3D 舞台…
        </div>
      )}
      {status === 'error' && (
        <div className="absolute inset-0 flex items-center justify-center text-[11px] text-zinc-400 text-center px-2">
          WebGL 暂不可用，已保持静默占位
        </div>
      )}
    </div>
  );
}
