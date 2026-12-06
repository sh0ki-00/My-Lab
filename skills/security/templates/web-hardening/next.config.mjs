// @ts-check
// 雛形: Next.js の next.config.mjs で、全部の道に守りのヘッダーを付ける。
// CSP は要求ごとの nonce が要るので、ここではなく proxy.ts（雛形は next-proxy.ts）で付ける。
// 決まりは skills/security/references/web-hardening.md にある。
const HSTS_MAX_AGE_S = 63072000;

const securityHeaders = [
  { key: 'Strict-Transport-Security', value: `max-age=${HSTS_MAX_AGE_S}; includeSubDomains` },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  { key: 'Permissions-Policy', value: 'geolocation=(), camera=(), microphone=()' },
  { key: 'Cross-Origin-Opener-Policy', value: 'same-origin' },
];

const nextConfig = {
  poweredByHeader: false,
  async headers() {
    return [{ source: '/:path*', headers: securityHeaders }];
  },
};

export default nextConfig;
