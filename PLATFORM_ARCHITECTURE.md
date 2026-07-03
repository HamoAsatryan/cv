# PLATFORM ARCHITECTURE

## 1. Six-Layer Platform Architecture

### 1.1 Data Ingestion Layer
- **Responsibilities**: Acquire and preprocess raw video streams
- **Inputs**: Raw video files/streams
- **Outputs**: Preprocessed video frames
- **Interfaces**: 
  - `open_video(path: str) -> VideoInfo`
  - `resolve_video(args: dict) -> str`
- **Dependencies**: 
  - `utils.py` (video I/O)
  - `config.yaml` (input sources)
- **Future Evolution**: Add support for multi-camera streams and real-time ingestion

### 1.2 Processing Layer
- **Responsibilities**: Perform computer vision analysis
- **Inputs**: Preprocessed video frames
- **Outputs**: Tracking data, detection events
- **Interfaces**: 
  - `process_entrance(cfg: Config, logger: Logger) -> List[dict]`
  - `process_indoor(cfg: Config, logger: Logger) -> List[dict]`
- **Dependencies**: 
  - `utils.py` (geometry calculations)
  - `config.py` (processing parameters)
- **Future Evolution**: Add ML model integration for behavior prediction

### 1.3 Data Storage Layer
- **Responsibilities**: Store processed data for analysis
- **Inputs**: Tracking data, detection events
- **Outputs**: Structured database records
- **Interfaces**: 
  - `save_events(events: List[dict], db_path: str) -> bool`
- **Dependencies**: 
  - `config.yaml` (storage configuration)
- **Future Evolution**: Implement PostgreSQL/MySQL integration

### 1.4 Analytics Layer
- **Responsibilities**: Derive business insights from data
- **Inputs**: Stored event data
- **Outputs**: Aggregated metrics
- **Interfaces**: 
  - `calculate_conversion_rate(events: List[dict]) -> float`
  - `generate_movement_heatmap(data: List[dict]) -> np.ndarray`
- **Dependencies**: 
  - `Data Storage Layer`
- **Future Evolution**: Add real-time analytics capabilities

### 1.5 Business Logic Layer
- **Responsibilities**: Implement retail-specific rules
- **Inputs**: Aggregated metrics
- **Outputs**: Operational decisions
- **Interfaces**: 
  - `detect_suspicious_activity(metrics: dict) -> bool`
- **Dependencies**: 
  - `Analytics Layer`
- **Future Evolution**: Add dynamic pricing and inventory management

### 1.6 UI Layer
- **Responsibilities**: Present data to end-users
- **Inputs**: Operational decisions
- **Outputs**: Visual dashboards
- **Interfaces**: 
  - `render_dashboard(metrics: dict) -> str`
- **Dependencies**: 
  - `Business Logic Layer`
- **Future Evolution**: Add web-based visualization tools

## 2. Current MVP Position
The MVP currently occupies the Data Ingestion and Processing layers, with partial implementation of the Data Storage layer. It lacks:
- Complete Data Storage implementation
- Analytics capabilities
- Business logic integration
- UI components

## 3. Exact Missing Components

### 3.1 Data Storage Layer
- **Responsibilities**: Store processed data for analysis
- **Inputs**: Tracking data, detection events
- **Outputs**: Structured database records
- **Interfaces**: 
  - `save_events(events: List[dict], db_path: str) -> bool`
- **Dependencies**: 
  - `config.yaml` (storage configuration)
- **Future Evolution**: Implement PostgreSQL/MySQL integration

### 3.2 Analytics Layer
- **Responsibilities**: Derive business insights from data
- **Inputs**: Stored event data
- **Outputs**: Aggregated metrics
- **Interfaces**: 
  - `calculate_conversion_rate(events: List[dict]) -> float`
  - `generate_movement_heatmap(data: List[dict]) -> np.ndarray`
- **Dependencies**: 
  - `Data Storage Layer`
- **Future Evolution**: Add real-time analytics capabilities

### 3.3 Business Logic Layer
- **Responsibilities**: Implement retail-specific rules
- **Inputs**: Aggregated metrics
- **Outputs**: Operational decisions
- **Interfaces**: 
  - `detect_suspicious_activity(metrics: dict) -> bool`
- **Dependencies**: 
  - `Analytics Layer`
- **Future Evolution**: Add dynamic pricing and inventory management

### 3.4 UI Layer
- **Responsibilities**: Present data to end-users
- **Inputs**: Operational decisions
- **Outputs**: Visual dashboards
- **Interfaces**: 
  - `render_dashboard(metrics: dict) -> str`
- **Dependencies**: 
  - `Business Logic Layer`
- **Future Evolution**: Add web-based visualization tools

## 4. Event Flow
1. Video stream → Data Ingestion Layer
2. Preprocessed frames → Processing Layer
3. Tracking data/events → Data Storage Layer
4. Stored data → Analytics Layer
5. Aggregated metrics → Business Logic Layer
6. Operational decisions → UI Layer

## 5. Data Flow
Raw video → Preprocessing → Tracking data → Storage → Analytics → Business decisions → UI visualization

## 6. Technology Stack per Layer

| Layer               | Technology Stack                                                                 |
|--------------------|----------------------------------------------------------------------------------|
| Data Ingestion     | OpenCV, FFmpeg, config.yaml                                                      |
| Processing         | Python, NumPy, OpenCV, config.py                                                 |
| Data Storage       | SQLite (temporary), PostgreSQL/MySQL (future)                                    |
| Analytics          | Python, NumPy, Pandas, ML models                                                 |
| Business Logic     | Python, custom scripts                                                           |
| UI                 | Web-based visualization tools (future)                                           |

## 7. Module Dependency Graph
