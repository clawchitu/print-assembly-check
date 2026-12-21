import { useState } from 'react';
import { SectionImage } from './SectionImage';
import './viewer.css';

/** 3D 出不来时占着那块地方的说明，有剖面图就先看图 */
export function NoStage({ insets, image: given, label }: { insets?: { top: number; right: number; bottom: number; left: number }; image?: string; label: string }) {
  const [hidden, hide] = useState<string | undefined>();
  const image = given === hidden ? undefined : given;
  return (
    <div className="viewer-note" style={insets}>
      <figure>
        {image && <SectionImage src={image} alt={`${label}（剖面图）`} onHide={() => hide(image)} />}
        <figcaption className="muted">3D 没能显示，{image ? '先看引擎画的剖面图。' : '文字结论不受影响。'}</figcaption>
      </figure>
    </div>
  );
}
