import numpy as np, cv2
z = np.load('wc.npz'); im = z['img'].astype(np.float32); R, G, B, N = [im[..., i] for i in range(4)]
L = (R + G + B) / 3; ndvi = (N - R) / (N + R + 1)
Lb = cv2.blur(L, (3, 3)); Nb = cv2.blur(N, (3, 3))
bgL = cv2.medianBlur(np.clip(L, 0, 255).astype(np.uint8), 61).astype(np.float32)
bgN = cv2.medianBlur(np.clip(N, 0, 255).astype(np.uint8), 61).astype(np.float32)
t = (ndvi > 0.15) & (Lb < bgL - 16) & (Nb > bgN * 0.72)
t = cv2.morphologyEx(t.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
t = cv2.morphologyEx(t, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
np.save('mask.npy', t.astype(bool))
rgb = cv2.cvtColor(z['img'][..., :3].copy(), cv2.COLOR_RGB2BGR); ov = rgb.copy(); ov[t.astype(bool)] = (0, 0, 255)
crop = lambda a: a[300:917, 0:1100]
cv2.imwrite('/home/claude/wc_mask.jpg', np.hstack([crop(rgb), crop(ov)]), [cv2.IMWRITE_JPEG_QUALITY, 85])
print(t.mean())
