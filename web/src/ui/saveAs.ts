/** 让浏览器把它存成文件 */
export function saveAs(what: Blob, name: string) {
  const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(what), download: name.replace(/[\\/:*?"<>|]/g, ' ') });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
