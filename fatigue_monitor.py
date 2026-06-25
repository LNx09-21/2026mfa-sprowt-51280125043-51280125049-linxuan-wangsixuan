import cv2
import mediapipe as mp
import numpy as np
import urllib.request

# ==================== 配置（按需修改）====================
ESP32_CAM_URL = 'http://10.237.136.236:81/stream'   # 修改为你的实际IP
EYE_CLOSED_THRESHOLD = 0.25        # EAR小于此值判断为闭眼
CLOSED_EYE_FRAMES_TRIGGER = 10     # 连续闭眼超过此帧数触发疲劳状态
EYE_OPEN_FRAMES_CLEAR = 8         # 连续睁眼超过此帧数解除疲劳状态

# ==================== 初始化 ====================
mp_face_mesh = mp.solutions.face_mesh
face_mesh = mp_face_mesh.FaceMesh(
    static_image_mode=False,
    refine_landmarks=True,
    min_detection_confidence=0.5
)
mp_drawing = mp.solutions.drawing_utils

print("正在连接ESP32-CAM...")
stream = urllib.request.urlopen(ESP32_CAM_URL)
bytes_buffer = b''
print("连接成功！")

# 状态变量
closed_frame_count = 0      # 当前连续闭眼的帧数
open_frame_count = 0        # 当前连续睁眼的帧数
is_drowsy = False           # 当前是否处于疲劳警报状态

# 眼睛关键点索引（mediapipe）
LEFT_EYE = [33, 160, 158, 133, 153, 144]
RIGHT_EYE = [362, 385, 387, 263, 373, 380]

def eye_aspect_ratio(landmarks, indices):
    pts = np.array([[landmarks[i].x, landmarks[i].y] for i in indices])
    vertical1 = np.linalg.norm(pts[1] - pts[5])
    vertical2 = np.linalg.norm(pts[2] - pts[4])
    horizontal = np.linalg.norm(pts[0] - pts[3])
    if horizontal == 0:
        return 0
    return (vertical1 + vertical2) / (2.0 * horizontal)

while True:
    # 从ESP32-CAM读取一帧
    bytes_buffer += stream.read(1024)
    a = bytes_buffer.find(b'\xff\xd8')
    b = bytes_buffer.find(b'\xff\xd9')
    if a != -1 and b != -1:
        jpg = bytes_buffer[a:b+2]
        bytes_buffer = bytes_buffer[b+2:]
        frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            continue
        
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = face_mesh.process(rgb)
        
        ear = 0.0
        face_detected = False
        
        if results.multi_face_landmarks:
            face_detected = True
            for face_landmarks in results.multi_face_landmarks:
                # 绘制人脸网格（可选）
                mp_drawing.draw_landmarks(frame, face_landmarks, mp_face_mesh.FACEMESH_CONTOURS)
                
                ear_left = eye_aspect_ratio(face_landmarks.landmark, LEFT_EYE)
                ear_right = eye_aspect_ratio(face_landmarks.landmark, RIGHT_EYE)
                ear = (ear_left + ear_right) / 2.0
                
                # --- 状态机：闭眼/睁眼计数 ---
                if ear < EYE_CLOSED_THRESHOLD:
                    # 当前帧闭眼
                    closed_frame_count += 1
                    open_frame_count = 0          # 中断睁眼连续计数
                else:
                    # 当前帧睁眼
                    open_frame_count += 1
                    closed_frame_count = 0        # 中断闭眼连续计数
                
                # 触发疲劳：连续闭眼足够多帧，且尚未处于疲劳状态
                if closed_frame_count >= CLOSED_EYE_FRAMES_TRIGGER and not is_drowsy:
                    is_drowsy = True
                    print("⚠️ 疲劳状态开始！")
                
                # 解除疲劳：连续睁眼足够多帧，且当前处于疲劳状态
                if open_frame_count >= EYE_OPEN_FRAMES_CLEAR and is_drowsy:
                    is_drowsy = False
                    print("✅ 疲劳状态解除。")
                
                break  # 只处理第一张脸
        
        # 如果没有检测到人脸，可考虑累计丢失帧数，但简单起见重置计数
        if not face_detected:
            closed_frame_count = 0
            open_frame_count = 0
            # 不自动解除疲劳，保留原状态，但可以根据需要自行修改
        
        # --- 显示调试信息 ---
        cv2.putText(frame, f"EAR: {ear:.2f}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv2.putText(frame, f"Closed frames: {closed_frame_count}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv2.putText(frame, f"Drowsy: {is_drowsy}", (10, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0) if not is_drowsy else (0, 0, 255), 2)
        
        # --- 持续警报显示 ---
        if is_drowsy:
            # 红色大文字
            cv2.putText(frame, "!!! DROWSINESS ALERT !!!", (50, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 4)
            # 红色边框（闪烁效果：根据帧索引每10帧变化一次）
            if (cv2.getTickCount() // 10) % 2 == 0:
                cv2.rectangle(frame, (0, 0), (frame.shape[1]-1, frame.shape[0]-1), (0, 0, 255), 8)
        
        cv2.imshow('Fatigue Detection - Continuous Alert', frame)
        if cv2.waitKey(5) & 0xFF == ord('q'):
            break

cv2.destroyAllWindows()
stream.close()