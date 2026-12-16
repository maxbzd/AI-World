// Three r160 recreates its caches on restore, but dispose listeners owned by
// old caches can stay on our shared CPU objects. Run them while their context
// is LOST: deleting an old handle after restore causes INVALID_OPERATION.
// dispose() releases the GPU allocation, not the geometry/texture source.
export function retire(...scenes) {
  const resources = new Set();
  const texture = (value) => {
    if (value?.isTexture && !value.isRenderTargetTexture && !value.isDepthTexture)
      resources.add(value);
  };
  for (const scene of scenes) {
    // The room's printed backdrop belongs to Scene, not to a mesh.
    texture(scene?.background);
    texture(scene?.environment);
    scene?.traverse((node) => {
      if (node.isInstancedMesh) resources.add(node);
      if (node.geometry) resources.add(node.geometry);
      if (node.shadow) resources.add(node.shadow);
      if (!node.material) return;
      for (const material of Array.isArray(node.material) ? node.material : [node.material]) {
        if (!material || resources.has(material)) continue;
        resources.add(material);
        Object.values(material).forEach(texture);
        for (const uniform of Object.values(material.uniforms || {})) texture(uniform?.value);
      }
    });
  }
  for (const resource of resources) resource.dispose();
}
