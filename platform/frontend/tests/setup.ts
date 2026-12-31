// Browser APIs Vuetify expects that happy-dom may not provide.
if (!('ResizeObserver' in globalThis)) {
  class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  ;(globalThis as any).ResizeObserver = ResizeObserver
}

if (typeof window !== 'undefined' && !window.visualViewport) {
  ;(window as any).visualViewport = {
    width: 1280,
    height: 800,
    addEventListener() {},
    removeEventListener() {},
  }
}
