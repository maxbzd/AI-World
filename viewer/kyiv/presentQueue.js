// A quick camera cut can retire a whole tile set while the driver still
// processes earlier draws. Keep only one exterior submission outstanding.
// Input and tile loading continue; the next frame uses the latest target.
export function presentQueue(gl) {
  let sync = null;
  let submitted = 0;
  let available = ['fenceSync', 'clientWaitSync', 'deleteSync'].every((op) => typeof gl[op] === 'function');
  function release() {
    if (sync && !gl.isContextLost()) gl.deleteSync(sync);
    sync = null;
  }
  function fallback() {
    available = false;
    console.warn('WebGL: не удалось подтвердить кадр, возвращаем обычную частоту отрисовки.');
  }
  return {
    release,
    busy() {
      // The driver can report loss before the canvas event is delivered,
      // even when there was no outstanding frame. Do not start a new shader.
      if (gl.isContextLost?.()) return true;
      if (!sync) return false;
      const status = gl.clientWaitSync(sync, 0, 0);
      // A faulty fence must not keep the camera locked indefinitely.
      const waiting = status === gl.TIMEOUT_EXPIRED;
      if (waiting && performance.now() - submitted < 45000) return true;
      release();
      if ((waiting || status === gl.WAIT_FAILED) && !gl.isContextLost()) fallback();
      return false;
    },
    sent() {
      if (!available || sync || gl.isContextLost()) return;
      sync = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
      submitted = performance.now();
      if (!sync && !gl.isContextLost()) fallback();
    },
  };
}
