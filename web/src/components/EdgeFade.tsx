import './edgeFade.css';

/**
 * What scrolls under a floating bar dissolves into the canvas before it reaches
 * the window's edge: it blurs more the further out it goes, and pales with it.
 * It fills its container's width and takes no pointer.
 */
export function EdgeFade({ edge }: { edge: 'top' | 'bottom' }) {
  return (
    <div className="edge-fade" data-edge={edge} aria-hidden>
      <i className="edge-fade-near" />
      <i className="edge-fade-far" />
    </div>
  );
}
