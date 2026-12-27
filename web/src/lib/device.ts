/** A name for this device that its owner recognizes in the list. */
export function deviceName(): string {
  const agent = navigator.userAgent;
  const browser =
    [
      ['Edg', 'Edge'],
      ['Firefox', 'Firefox'],
      ['SamsungBrowser', 'Samsung Internet'],
      ['Chrome', 'Chrome'],
      ['Safari', 'Safari'],
    ].find(([token]) => agent.includes(token!))?.[1] ?? 'Browser';
  const system =
    ['Android', 'iPhone', 'iPad', 'Windows', 'Mac', 'Linux'].find((name) => agent.includes(name)) ??
    '';
  return system ? `${browser} (${system})` : browser;
}
