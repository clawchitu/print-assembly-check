// 3D 那一大块单独打包：先出界面和结论，3D 后到。
import { loadPart } from '../three/loader';
import { Viewer3D, type Viewer3DProps } from '../ui/Viewer3D';
import { OWN, partMesh } from '../assemble/service';
import { meshUrl } from './source';

const loadMesh = (file: string) => (file.startsWith(OWN) ? loadPart(file, () => partMesh(file.slice(OWN.length))) : loadPart(meshUrl(file)));
export default function Stage(props: Omit<Viewer3DProps, 'loadMesh'>) {
  return <Viewer3D {...props} loadMesh={loadMesh} />;
}
