/** Not part of the published types, and only in some browsers and with https. */
interface UserAgentData {
  getHighEntropyValues(hints: string[]): Promise<{ model?: string }>;
}

/** A name for this device that its owner recognizes in the list, for example "Pixel 8 Pro". */
export async function deviceName(): Promise<string> {
  const { userAgentData } = navigator as { userAgentData?: UserAgentData };
  const values = await userAgentData?.getHighEntropyValues(['model']).catch(() => undefined);
  return values?.model || browserName();
}

/** Browser and system, for example "Chrome (Linux)". */
export function browserName(): string {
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
