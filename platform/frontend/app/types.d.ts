declare module '#app' {
  interface PageMeta {
    /**
     * Facilitator page. The middleware skips the team check; the page itself shows a
     * "sign in as facilitator" state when the viewer is not staff.
     */
    staffOnly?: boolean
  }
}

export {}
