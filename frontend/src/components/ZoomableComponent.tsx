import React, { useState } from 'react';
import {
  TransformWrapper,
  TransformComponent,
  useTransformEffect
} from 'react-zoom-pan-pinch';
import { Button } from 'antd';
import { PlusOutlined, MinusOutlined, ReloadOutlined } from '@ant-design/icons';

interface ZoomableComponentProps {
  children?: React.ReactNode;
}

const ZoomableComponent: React.FC<ZoomableComponentProps> = ({ children }) => {
  const [hovered, setHovered] = useState(false);

  return (
    <div
      style={{ width: '100%', height: '100%', position: 'relative' }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <TransformWrapper
        minScale={0.5}
        maxScale={2}
        wheel={{ disabled: true }}
      >
        {({ zoomIn, zoomOut, resetTransform }) => (
          <>
            <TransformComponent
              wrapperStyle={{ width: '100%', height: '100%', overflowY: 'auto', overflowX: 'hidden' }}
              contentStyle={{ 
                width: '100%', 
                height: '100%', 
                backgroundColor: 'rgba(0,0,0,0.2)' // Set background color
              }}
            >
              {children || null}
            </TransformComponent>
            {hovered && (
              <ControlPanel
                zoomIn={zoomIn}
                zoomOut={zoomOut}
                resetTransform={resetTransform}
              />
            )}
          </>
        )}
      </TransformWrapper>
    </div>
  );
};

interface ControlPanelProps {
  zoomIn: () => void;
  zoomOut: () => void;
  resetTransform: () => void;
}

const ControlPanel: React.FC<ControlPanelProps> = ({
  zoomIn,
  zoomOut,
  resetTransform
}) => {
  const [scale, setScale] = useState(1);
  const [overlayHovered, setOverlayHovered] = useState(false);

  useTransformEffect(({ state }) => {
    setScale(state.scale);
  });

  // Common style override for white outline buttons
  const whiteButtonStyle: React.CSSProperties = {
    backgroundColor: 'transparent',
    border: '1px solid #fff',
    color: '#fff',
    boxShadow: 'none',
    outline: 'none'

  };

  return (
    <div
      style={{
        ...overlayStyle,
        backgroundColor: `rgba(0, 0, 0, ${overlayHovered ? 0.9 : 0.3})`
      }}
      onMouseEnter={() => setOverlayHovered(true)}
      onMouseLeave={() => setOverlayHovered(false)}
    >
      {scale !== 1 && (
        <Button
          shape="circle"
          icon={<ReloadOutlined />}
          onClick={(e) => {
            e.stopPropagation();
            resetTransform();
          }}
          style={whiteButtonStyle}
        />
      )}
      <Button
        shape="circle"
        icon={<PlusOutlined />}
        onClick={(e) => {
          e.stopPropagation();
          zoomIn();
        }}
        style={whiteButtonStyle}
      />
      <Button
        shape="circle"
        icon={<MinusOutlined />}
        onClick={(e) => {
          e.stopPropagation();
          zoomOut();
        }}
        style={whiteButtonStyle}
      />
    </div>
  );
};

const overlayStyle: React.CSSProperties = {
  position: 'absolute',
  bottom: '10px',
  right: '20px',
  borderRadius: '4px',
  padding: '8px',
  display: 'flex',
  gap: '8px',
  alignItems: 'center',
  pointerEvents: 'auto',
  flexDirection: 'column',
  transition: 'background-color 0.3s ease'
};


export default ZoomableComponent;
