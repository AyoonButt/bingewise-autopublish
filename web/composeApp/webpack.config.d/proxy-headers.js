// Add robust headers to TasteDive proxy to attempt Cloudflare bypass
{
    const config = module.exports;
    if (config.devServer && config.devServer.proxy) {
        const proxy = config.devServer.proxy;
        for (const key of Object.keys(proxy)) {
            const entry = proxy[key];
            if (entry.target && entry.target.includes('tastedive.com')) {
                const originalOnProxyReq = entry.onProxyReq;
                entry.onProxyReq = function(proxyReq, req, res) {
                    // Set high-fidelity desktop browser headers
                    proxyReq.setHeader('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36');
                    proxyReq.setHeader('Accept', 'application/json, text/plain, */*');
                    proxyReq.setHeader('Accept-Language', 'en-US,en;q=0.9');
                    proxyReq.setHeader('Cache-Control', 'no-cache');
                    proxyReq.setHeader('Pragma', 'no-cache');
                    proxyReq.setHeader('Sec-Ch-Ua', '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"');
                    proxyReq.setHeader('Sec-Ch-Ua-Mobile', '?0');
                    proxyReq.setHeader('Sec-Ch-Ua-Platform', '"Windows"');
                    proxyReq.setHeader('Sec-Fetch-Dest', 'empty');
                    proxyReq.setHeader('Sec-Fetch-Mode', 'cors');
                    proxyReq.setHeader('Sec-Fetch-Site', 'same-origin');
                    proxyReq.setHeader('Referer', 'https://tastedive.com/read/api');
                    proxyReq.setHeader('Origin', 'https://tastedive.com');
                    proxyReq.setHeader('Host', 'tastedive.com');

                    // Scrub all non-standard headers
                    const scrubList = ['x-ktor-request-id', 'x-request-id', 'via', 'connection'];
                    scrubList.forEach(h => proxyReq.removeHeader(h));

                    if (originalOnProxyReq) {
                        originalOnProxyReq(proxyReq, req, res);
                    }
                };
                console.log('[proxy-headers] Configured TasteDive proxy with robust bypass headers');
            }
        }
    }
}
