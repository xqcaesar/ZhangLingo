/* Optional artwork tool. Only the distributed ICO is needed at runtime.
 * Run node tests/build-icons.cjs with sharp 0.35.6 available to Node.js. */
const fs = require('node:fs/promises');
const path = require('node:path');
const sharp = require('sharp');
const root = path.resolve(__dirname, '..');

async function build() {
  const sizes = new Set([80, 112, 128, 256]);
  for (let percent = 100; percent <= 400; percent += 25) {
    for (const base of [16, 24, 32]) sizes.add((base * percent) / 100);
  }
  const art = path.join(root, 'static/art');
  const standard = await fs.readFile(path.join(art, 'owl.svg'));
  const compact = await fs.readFile(path.join(art, 'owl-compact.svg'));
  const header = Buffer.alloc(6 + 16 * sizes.size);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(sizes.size, 4);
  let offset = header.length;
  const chunks = [header];
  for (const [index, size] of [...sizes].sort((a, b) => a - b).entries()) {
    const data = await sharp(size <= 24 ? compact : standard, { density: 960 })
      .resize(size, size)
      .png({ compressionLevel: 9 })
      .toBuffer();
    const address = 6 + 16 * index;
    header[address] = header[address + 1] = size === 256 ? 0 : size;
    header.writeUInt16LE(1, address + 4);
    header.writeUInt16LE(32, address + 6);
    header.writeUInt32LE(data.length, address + 8);
    header.writeUInt32LE(offset, address + 12);
    chunks.push(data);
    offset += data.length;
  }
  await fs.writeFile(path.join(root, 'zhanglingo.ico'), Buffer.concat(chunks));
  console.log('Generated', sizes.size, 'native icon sizes');
}

build().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
