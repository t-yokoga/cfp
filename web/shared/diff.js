// Longest common subsequence. Store only the direction of each step.
export function diff(before, after) {
  const lines = text => text ? text.replace(/\r?\n$/, '').split(/\r?\n/) : [];
  const a = lines(before), b = lines(after);
  const changes = [];
  if (a.length * b.length > 5000000) {
    return [...a.map(text => ['remove',text]), ...b.map(text => ['add',text])];
  }
  const steps = new Uint8Array(a.length * b.length);
  const lengths = new Uint32Array(b.length + 1);
  for (let i = a.length - 1; i >= 0; i--) {
    let diagonal = 0;
    for (let j = b.length - 1; j >= 0; j--) {
      const down = lengths[j];
      if (a[i] === b[j]) lengths[j] = diagonal + 1;
      else {
        steps[i*b.length+j] = down >= lengths[j+1] ? 1 : 2;
        lengths[j] = Math.max(down, lengths[j+1]);
      }
      diagonal = down;
    }
  }
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    const step = steps[i*b.length+j];
    if (j === b.length || (i < a.length && step === 1)) changes.push(['remove',a[i++]]);
    else if (i === a.length || step === 2) changes.push(['add',b[j++]]);
    else { i++; j++; }
  }
  return changes;
}
