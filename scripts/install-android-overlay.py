#!/usr/bin/env python3
"""Install Bosley's native Android always-on-top floating bar into a generated Capacitor project."""
from pathlib import Path
import re

root = Path("android")
# The floating bulb uses Android's AssetManager directly; no extra AndroidX dependency is needed.
manifest = root / "app/src/main/AndroidManifest.xml"
if not manifest.exists():
    raise SystemExit("Generated AndroidManifest.xml not found")
text = manifest.read_text()
if "android.permission.RECORD_AUDIO" not in text:
    text = text.replace("<application", '<uses-permission android:name="android.permission.RECORD_AUDIO" />\n    <application', 1)
for permission in ("android.permission.MODIFY_AUDIO_SETTINGS", "android.permission.FOREGROUND_SERVICE", "android.permission.FOREGROUND_SERVICE_SPECIAL_USE", "android.permission.FOREGROUND_SERVICE_MEDIA_PROJECTION", "android.permission.POST_NOTIFICATIONS"):
    if permission not in text:
        text = text.replace("<application", f'<uses-permission android:name="{permission}" />\n    <application', 1)
if "SYSTEM_ALERT_WINDOW" not in text:
    text = text.replace("<manifest ", '<manifest xmlns:tools="http://schemas.android.com/tools" ', 1) if 'xmlns:tools=' not in text else text
    text = text.replace("<application", '<uses-permission android:name="android.permission.SYSTEM_ALERT_WINDOW" />\n    <application', 1)
if "BosleyOverlayService" not in text:
    text = text.replace("</application>", '        <service android:name=".BosleyOverlayService" android:exported="false" android:stopWithTask="false" android:foregroundServiceType="specialUse|mediaProjection"><property android:name="android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE" android:value="User-enabled floating Bosley companion and visual guide" /></service>\n    </application>')
else:
    text = re.sub(r'<service([^>]*android:name="\.BosleyOverlayService"[^>]*)/>', r'<service\1 android:stopWithTask="false" android:foregroundServiceType="specialUse|mediaProjection"><property android:name="android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE" android:value="User-enabled floating Bosley companion, visual guide and screen capture" /></service>', text)
# Bosley text sharing intent filters: users explicitly choose Bosley from Android's
# Share or Process Text menu. The app receives only the selected/shared text.
if "Bosley text sharing intent filters" not in text:
    main_activity = re.search(r'<activity\b(?=[^>]*android:name="[^"]*MainActivity")[^>]*>[\s\S]*?</activity>', text)
    if not main_activity:
        raise SystemExit("MainActivity manifest entry not found; cannot safely register text sharing")
    activity_block = main_activity.group(0)
    share_filters = """
            <intent-filter android:label="Bosley">
                <action android:name="android.intent.action.SEND" />
                <category android:name="android.intent.category.DEFAULT" />
                <data android:mimeType="text/plain" />
            </intent-filter>
            <intent-filter android:label="Bosley">
                <action android:name="android.intent.action.PROCESS_TEXT" />
                <category android:name="android.intent.category.DEFAULT" />
                <data android:mimeType="text/plain" />
            </intent-filter>"""
    activity_block = activity_block.replace("</activity>", share_filters + "\n        </activity>")
    text = text[:main_activity.start()] + activity_block + text[main_activity.end():]
    text = text.replace("<application", '<application', 1)
manifest.write_text(text)
accessibility_service = '''        <service android:name=".BosleyTargetAccessibilityService" android:permission="android.permission.BIND_ACCESSIBILITY_SERVICE" android:exported="true" android:label="@string/bosley_accessibility_label"><intent-filter><action android:name="android.accessibilityservice.AccessibilityService" /></intent-filter><meta-data android:name="android.accessibilityservice" android:resource="@xml/bosley_accessibility_service" /></service>'''
if "BosleyTargetAccessibilityService" not in text:
    text = text.replace("</application>", accessibility_service + "\n    </application>")
manifest.write_text(text)
# The guide target finder is explicitly user-enabled in Android Accessibility settings.
# It inspects visible control labels and bounds only after the user taps Find target.
res = root / "app/src/main/res"
(res / "xml").mkdir(parents=True, exist_ok=True)
(res / "values").mkdir(parents=True, exist_ok=True)
(res / "xml/bosley_accessibility_service.xml").write_text("""<?xml version="1.0" encoding="utf-8"?>
<accessibility-service xmlns:android="http://schemas.android.com/apk/res/android"
    android:accessibilityEventTypes="typeWindowStateChanged|typeWindowsChanged"
    android:accessibilityFeedbackType="feedbackGeneric"
    android:accessibilityFlags="flagRetrieveInteractiveWindows|flagReportViewIds"
    android:canRetrieveWindowContent="true"
    android:notificationTimeout="100"
    android:description="@string/bosley_accessibility_description" />
""")
(res / "values/bosley_accessibility_strings.xml").write_text("""<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="bosley_accessibility_label">Bosley visual guide</string>
    <string name="bosley_accessibility_description">Only reads the currently focused editable text field when you tap Read active text in the floating card. Password fields are excluded. It does not monitor typing, record screen content, click, or type.</string>
</resources>
""")

src = root / "app/src/main/java/com/bosley/companion"
src.mkdir(parents=True, exist_ok=True)
(src / "BosleyTargetAccessibilityService.java").write_text(r'''package com.bosley.companion;

import android.accessibilityservice.AccessibilityService;
import android.os.Handler;
import android.os.Looper;
import android.view.accessibility.AccessibilityNodeInfo;
import android.text.InputType;
import java.util.function.Consumer;

/**
 * Read-only, user-triggered access to the currently focused editable field.
 * No text-change events are subscribed to and no gestures or input are performed.
 */
public final class BosleyTargetAccessibilityService extends AccessibilityService {
  private static volatile BosleyTargetAccessibilityService instance;
  private final Handler mainHandler = new Handler(Looper.getMainLooper());

  @Override public void onServiceConnected() {
    super.onServiceConnected();
    instance = this;
  }

  @Override public void onAccessibilityEvent(android.view.accessibility.AccessibilityEvent event) {
    // Intentionally do not inspect events or collect text in the background.
  }

  @Override public void onInterrupt() { }

  @Override public void onDestroy() {
    if (instance == this) instance = null;
    super.onDestroy();
  }

  public static void readFocusedText(Consumer<String> callback) {
    BosleyTargetAccessibilityService service = instance;
    if (service == null) {
      callback.accept(null);
      return;
    }
    service.mainHandler.post(() -> {
      String result = null;
      AccessibilityNodeInfo field = null;
      try {
        field = service.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (field != null && field.isEditable() && !field.isPassword()) {
          CharSequence value = field.getText();
          if (value != null) result = value.toString();
          if (result != null && result.length() > 6000) result = result.substring(0, 6000);
        }
      } catch (Exception ignored) {
        result = null;
      } finally {
        if (field != null) field.recycle();
      }
      callback.accept(result);
    });
  }
}
''')

(src / "BosleyOverlayService.java").write_text(r'''package com.bosley.companion;
import android.app.*;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.*;
import android.webkit.*;
import android.graphics.PixelFormat;
import android.util.DisplayMetrics;

public class BosleyOverlayService extends Service {
  static final String ACTION_BULB_SHOW="com.bosley.companion.BULB_SHOW", ACTION_BULB_ACTIVE="com.bosley.companion.BULB_ACTIVE", ACTION_BULB_IDLE="com.bosley.companion.BULB_IDLE", ACTION_BULB_HIDE="com.bosley.companion.BULB_HIDE";
  static final String ACTION_PULSE_SHOW="com.bosley.companion.PULSE_SHOW", ACTION_CAPTURE_PROMPT="com.bosley.companion.CAPTURE_PROMPT", ACTION_SHOW="com.bosley.companion.SHOW_OVERLAY", ACTION_HIDE="com.bosley.companion.HIDE_OVERLAY", ACTION_STYLE="com.bosley.companion.STYLE_OVERLAY", ACTION_GUIDE="com.bosley.companion.SHOW_GUIDE", ACTION_HIDE_GUIDE="com.bosley.companion.HIDE_GUIDE", ACTION_TARGET="com.bosley.companion.GUIDE_TARGET_UPDATE", ACTION_CAPTURE_START="com.bosley.companion.CAPTURE_START", ACTION_CAPTURE_STOP="com.bosley.companion.CAPTURE_STOP";
  int widgetWidth=44,widgetHeight=44,cornerDp=18,borderDp=1,eyeWidth=9,eyeHeight=17,eyeGapDp=8; String eyeShape="soft-square";
  WindowManager wm; View bar,bulb,capturePrompt,pulsePanel; WindowManager.LayoutParams pulsePanelLp; WindowManager.LayoutParams capturePromptLp; Handler bulbHandler=new Handler(Looper.getMainLooper()); boolean bulbInUse=false; Runnable hideBulbTask=()->{if(!bulbInUse)hideBulb();}; WindowManager.LayoutParams lp,bulbLp; View guideLine,guideCard,guideTarget; WindowManager.LayoutParams guideLineLp,guideCardLp,guideTargetLp; String guideInstruction="Follow the tether to the next step."; String guideTargetLabel="Target not searched yet"; TextView guideStatusView; float guideTargetX=.55f,guideTargetY=.55f;
  static final String CHANNEL_ID="bosley_floating_companion";
  void promoteToForeground(){
    if(Build.VERSION.SDK_INT>=26){
      NotificationManager manager=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);
      if(manager!=null)manager.createNotificationChannel(new NotificationChannel(CHANNEL_ID,"Bosley floating companion",NotificationManager.IMPORTANCE_LOW));
    }
    Intent open=new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP);
    PendingIntent pending=PendingIntent.getActivity(this,701,open,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
    Notification.Builder builder=Build.VERSION.SDK_INT>=26?new Notification.Builder(this,CHANNEL_ID):new Notification.Builder(this);
    Notification notification=builder
      .setSmallIcon(android.R.drawable.ic_dialog_info)
      .setContentTitle("Bosley floating companion is active")
      .setContentText("The floating widget can stay visible while you use other apps.")
      .setContentIntent(pending).setOngoing(true).setCategory(Notification.CATEGORY_SERVICE).build();
    if(Build.VERSION.SDK_INT>=34)startForeground(701,notification,android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
    else startForeground(701,notification);
  }
  void promoteToCaptureForeground(){
    if(Build.VERSION.SDK_INT<34)return;
    NotificationManager manager=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);
    if(manager!=null)manager.createNotificationChannel(new NotificationChannel(CHANNEL_ID,"Bosley floating companion",NotificationManager.IMPORTANCE_LOW));
    Intent open=new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP);
    PendingIntent pending=PendingIntent.getActivity(this,701,open,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
    Notification notification=new Notification.Builder(this,CHANNEL_ID).setSmallIcon(android.R.drawable.ic_dialog_info)
      .setContentTitle("Bosley is capturing your screen").setContentText("One-time screen capture requested by you.")
      .setContentIntent(pending).setOngoing(true).setCategory(Notification.CATEGORY_SERVICE).build();
    startForeground(701,notification,android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE|android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
  }
  void stopCaptureForeground(){
    if(Build.VERSION.SDK_INT>=34){
      NotificationManager manager=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);
      if(manager!=null)manager.createNotificationChannel(new NotificationChannel(CHANNEL_ID,"Bosley floating companion",NotificationManager.IMPORTANCE_LOW));
      Intent open=new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP);
      PendingIntent pending=PendingIntent.getActivity(this,701,open,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
      Notification notification=new Notification.Builder(this,CHANNEL_ID).setSmallIcon(android.R.drawable.ic_dialog_info)
        .setContentTitle("Bosley floating companion is active").setContentText("The floating widget can stay visible while you use other apps.")
        .setContentIntent(pending).setOngoing(true).setCategory(Notification.CATEGORY_SERVICE).build();
      startForeground(701,notification,android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
    }
  }
  @Override public void onCreate(){super.onCreate();wm=(WindowManager)getSystemService(WINDOW_SERVICE);promoteToForeground();}
  @Override public int onStartCommand(Intent i,int flags,int id){
    if(i!=null && ACTION_CAPTURE_PROMPT.equals(i.getAction())){showCapturePrompt();return START_STICKY;}
    if(i!=null && ACTION_PULSE_SHOW.equals(i.getAction())){showPulsePanel();return START_STICKY;}
    if(i!=null && ACTION_BULB_SHOW.equals(i.getAction())){showBulb();return START_STICKY;}
    if(i!=null && ACTION_BULB_ACTIVE.equals(i.getAction())){bulbInUse=true;bulbHandler.removeCallbacks(hideBulbTask);if(bulb==null)showBulb();return START_STICKY;}
    if(i!=null && ACTION_BULB_IDLE.equals(i.getAction())){bulbInUse=false;scheduleBulbHide();return START_STICKY;}
    if(i!=null && ACTION_BULB_HIDE.equals(i.getAction())){bulbInUse=false;hideBulb();return START_STICKY;}
    if(i!=null && ACTION_CAPTURE_START.equals(i.getAction())){promoteToCaptureForeground();return START_NOT_STICKY;}
    if(i!=null && ACTION_CAPTURE_STOP.equals(i.getAction())){stopCaptureForeground();if(bar==null&&guideLine==null&&guideCard==null)stopSelf();return START_NOT_STICKY;}
    if(i!=null && ACTION_HIDE.equals(i.getAction())){removeBar();removePulsePanel();stopSelf();return START_NOT_STICKY;}
    if(i!=null && ACTION_HIDE_GUIDE.equals(i.getAction())){removeGuide();return START_STICKY;}
    if(i!=null && ACTION_TARGET.equals(i.getAction())){updateGuideTarget(i);return START_STICKY;}
    if(i!=null && ACTION_GUIDE.equals(i.getAction())){guideInstruction=i.getStringExtra("instruction")!=null?i.getStringExtra("instruction"):"Follow the tether to the next step.";if(!Settings.canDrawOverlays(this)){Intent p=new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);startActivity(p);return START_NOT_STICKY;}showGuide();return START_STICKY;}
    if(i!=null){widgetWidth=i.getIntExtra("widgetWidth",widgetWidth);widgetHeight=i.getIntExtra("widgetHeight",widgetHeight);cornerDp=i.getIntExtra("cornerDp",cornerDp);borderDp=i.getIntExtra("borderDp",borderDp);eyeWidth=i.getIntExtra("eyeWidth",eyeWidth);eyeHeight=i.getIntExtra("eyeHeight",eyeHeight);eyeGapDp=i.getIntExtra("eyeGapDp",eyeGapDp);eyeShape=i.getStringExtra("eyeShape")!=null?i.getStringExtra("eyeShape"):eyeShape;}
    if(ACTION_STYLE.equals(i==null?null:i.getAction())){removeBar();}
    if(!Settings.canDrawOverlays(this)){Intent p=new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);startActivity(p);return START_NOT_STICKY;}
    showBar();return START_STICKY;
  }
  static class GhostMascotView extends View {
    final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
    final Path ghost=new Path();
    final Path accent=new Path();
    GhostMascotView(Context context){super(context);setContentDescription("Bosley floating ghost companion. Tap to open, hold to talk, and reposition with a touch gesture.");setLayerType(View.LAYER_TYPE_SOFTWARE,null);}
    @Override protected void onDraw(Canvas canvas){
      super.onDraw(canvas);
      float sx=getWidth()/120f,sy=getHeight()/112f;
      canvas.save();canvas.scale(sx,sy);
      paint.setStyle(Paint.Style.FILL);paint.setColor(Color.WHITE);paint.setShadowLayer(5,0,4,0x88000000);
      ghost.reset();ghost.moveTo(60,8);ghost.cubicTo(34,8,18,27,18,52);ghost.lineTo(18,92);ghost.cubicTo(18,97,22,99,26,96);ghost.lineTo(37,87);ghost.lineTo(49,97);ghost.cubicTo(52,99,55,99,58,96);ghost.lineTo(60,94);ghost.lineTo(72,102);ghost.cubicTo(75,104,78,103,80,100);ghost.lineTo(89,88);ghost.lineTo(97,95);ghost.cubicTo(101,98,105,96,105,91);ghost.lineTo(102,52);ghost.cubicTo(102,27,86,8,60,8);ghost.close();canvas.drawPath(ghost,paint);paint.clearShadowLayer();
      paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(3.4f);paint.setStrokeJoin(Paint.Join.ROUND);paint.setColor(Color.rgb(16,24,32));canvas.drawPath(ghost,paint);
      paint.setStyle(Paint.Style.FILL);paint.setColor(Color.rgb(5,5,5));
      float phase=android.os.SystemClock.uptimeMillis()%5100;float blink=(phase>2350&&phase<2490)?.12f:1f;
      canvas.save();canvas.translate(45,51);canvas.scale(1,blink);canvas.drawOval(-7.2f,-10.2f,7.2f,10.2f,paint);canvas.restore();
      canvas.save();canvas.translate(75,51);canvas.scale(1,blink);canvas.drawOval(-7.2f,-10.2f,7.2f,10.2f,paint);canvas.restore();
      canvas.restore();
      if(blink<1f)postInvalidateDelayed(35);else postInvalidateDelayed(Math.max(40,(long)(5100-phase)));
    }
  }
  String floatingStyle(){return getSharedPreferences("bosley_pulse",MODE_PRIVATE).getString("appearance","minimal");}
  void applyFloatingStyle(String style){getSharedPreferences("bosley_pulse",MODE_PRIVATE).edit().putString("appearance",style).apply();removeBar();showBar();}
  void showBar(){if(bar!=null)return;
    String style=floatingStyle(); final int widgetSize="island".equals(style)?dp(76):("ghost".equals(style)?dp(44):dp(40));
    View launcher;
    if("ghost".equals(style)){launcher=new GhostMascotView(this);}
    else{
      launcher=new View(this){final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);@Override protected void onDraw(Canvas c){super.onDraw(c);float inset=dp(1);p.setColor(Color.BLACK);p.setStyle(Paint.Style.FILL);c.drawRoundRect(inset,inset,getWidth()-inset,getHeight()-inset,"island".equals(style)?getHeight()/2f:getWidth()/2f,"island".equals(style)?getHeight()/2f:getWidth()/2f,p);p.setColor(Color.rgb(62,72,80));p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(dp(1));c.drawRoundRect(inset,inset,getWidth()-inset,getHeight()-inset,"island".equals(style)?getHeight()/2f:getWidth()/2f,"island".equals(style)?getHeight()/2f:getWidth()/2f,p);}};
      launcher.setContentDescription("Bosley floating companion. Tap to open Pulse; move by dragging.");
    }
    GradientDrawable bg=new GradientDrawable();bg.setColor(Color.BLACK);bg.setCornerRadius("island".equals(style)?dp(24):dp(40));bg.setStroke(dp(1),Color.rgb(55,65,72));launcher.setBackground(bg);launcher.setElevation(dp(10));bar=launcher;
    lp=new WindowManager.LayoutParams(widgetSize,"island".equals(style)?dp(34):widgetSize,Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,PixelFormat.TRANSLUCENT);
    lp.gravity=Gravity.TOP|Gravity.START;
    DisplayMetrics screen=new DisplayMetrics();wm.getDefaultDisplay().getRealMetrics(screen);int screenWidth=screen.widthPixels,screenHeight=screen.heightPixels;
    android.content.SharedPreferences prefs=getSharedPreferences("bosley_pulse",MODE_PRIVATE);
    lp.x=Math.max(0,Math.min(screenWidth-widgetSize,prefs.getInt("x",screenWidth-widgetSize-dp(10))));
    lp.y=Math.max(dp(24),Math.min(screenHeight-widgetSize,prefs.getInt("y",Math.max(dp(72),(int)(screenHeight*.36f)))));
    launcher.setOnTouchListener(new View.OnTouchListener(){float sx,sy;int ox,oy;long down;boolean moved,longPressed;Handler gestureHandler=new Handler(Looper.getMainLooper());Runnable holdAction=()->{if(!moved){longPressed=true;openCompanion("voice");}};
      public boolean onTouch(View v,android.view.MotionEvent e){switch(e.getAction()){
        case MotionEvent.ACTION_DOWN:sx=e.getRawX();sy=e.getRawY();ox=lp.x;oy=lp.y;down=System.currentTimeMillis();moved=false;longPressed=false;gestureHandler.postDelayed(holdAction,480);return true;
        case MotionEvent.ACTION_MOVE:if(Math.abs(e.getRawX()-sx)>8||Math.abs(e.getRawY()-sy)>8){moved=true;gestureHandler.removeCallbacks(holdAction);lp.x=Math.max(0,Math.min(screenWidth-widgetSize,ox+(int)(e.getRawX()-sx)));lp.y=Math.max(dp(24),Math.min(screenHeight-widgetSize,oy+(int)(e.getRawY()-sy)));try{wm.updateViewLayout(bar,lp);}catch(Exception ignored){}}return true;
        case MotionEvent.ACTION_UP:gestureHandler.removeCallbacks(holdAction);if(moved)getSharedPreferences("bosley_pulse",MODE_PRIVATE).edit().putInt("x",lp.x).putInt("y",lp.y).apply();else if(!longPressed&&System.currentTimeMillis()-down<480){bulbInUse=false;hideBulb();if(pulsePanel!=null)removePulsePanel();else showPulsePanel();}return true;
        case MotionEvent.ACTION_CANCEL:gestureHandler.removeCallbacks(holdAction);return true;
      }return true;}});
    try{wm.addView(bar,lp);}catch(Exception e){bar=null;}
  }
  TextView pulseButton(String label){
    TextView button=new TextView(this);button.setText(label);button.setTextColor(Color.WHITE);button.setTextSize(12);button.setGravity(Gravity.CENTER);button.setTypeface(null,android.graphics.Typeface.BOLD);button.setPadding(dp(9),dp(10),dp(9),dp(10));
    GradientDrawable bg=new GradientDrawable();bg.setColor(Color.rgb(27,39,48));bg.setCornerRadius(dp(12));bg.setStroke(dp(1),Color.rgb(91,119,134));button.setBackground(bg);button.setClickable(true);button.setFocusable(true);return button;
  }
  void launchPulseAction(String action,String command){
    Intent intent=new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP).putExtra("bosley_quick_action",action);
    if(command!=null&&!command.trim().isEmpty())intent.putExtra("bosley_pulse_command",command.trim().substring(0,Math.min(2000,command.trim().length())));
    removePulsePanel();startActivity(intent);
  }
  void showPulsePanel(){
    if(pulsePanel!=null||!Settings.canDrawOverlays(this))return;
    LinearLayout card=new LinearLayout(this);card.setOrientation(LinearLayout.VERTICAL);card.setPadding(dp(14),dp(12),dp(14),dp(12));
    GradientDrawable surface=new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{Color.rgb(25,38,48),Color.rgb(5,10,15)});surface.setCornerRadius(dp(22));surface.setStroke(dp(1),Color.rgb(112,145,164));card.setBackground(surface);card.setElevation(dp(18));
    TextView heading=new TextView(this);heading.setText("BOSLEY PULSE   ·   STANDBY");heading.setTextColor(Color.rgb(216,239,250));heading.setTextSize(11);heading.setTypeface(null,android.graphics.Typeface.BOLD);heading.setPadding(0,0,0,dp(8));card.addView(heading);
    EditText command=new EditText(this);command.setSingleLine(true);command.setTextColor(Color.WHITE);command.setHintTextColor(Color.rgb(145,164,175));command.setHint("Ask Bosley to do something…");command.setTextSize(14);command.setPadding(dp(11),dp(7),dp(11),dp(7));GradientDrawable inputBg=new GradientDrawable();inputBg.setColor(Color.rgb(3,8,12));inputBg.setCornerRadius(dp(12));inputBg.setStroke(dp(1),Color.rgb(69,91,105));command.setBackground(inputBg);card.addView(command,new LinearLayout.LayoutParams(-1,dp(48)));
    LinearLayout row=new LinearLayout(this);row.setOrientation(LinearLayout.HORIZONTAL);row.setPadding(0,dp(9),0,0);
    String[][] actions={{"CHAT","pulse-chat"},{"VOICE","voice"},{"AUTOMATE","pulse-automation"},{"WRITE","writing"}};
    for(String[] item:actions){TextView b=pulseButton(item[0]);LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(0,dp(44),1);p.setMargins(dp(2),0,dp(2),0);row.addView(b,p);b.setOnClickListener(v->launchPulseAction(item[1],null));}
    card.addView(row);
    LinearLayout styles=new LinearLayout(this);styles.setOrientation(LinearLayout.HORIZONTAL);styles.setPadding(0,dp(7),0,0);
    String[][] looks={{"BLACK","minimal"},{"ISLAND","island"},{"GHOST","ghost"}};
    for(String[] look:looks){TextView choice=pulseButton(look[0]);LinearLayout.LayoutParams choiceLp=new LinearLayout.LayoutParams(0,dp(34),1);choiceLp.setMargins(dp(2),0,dp(2),0);styles.addView(choice,choiceLp);choice.setOnClickListener(v->{applyFloatingStyle(look[1]);});}
    card.addView(styles);
    LinearLayout footer=new LinearLayout(this);footer.setOrientation(LinearLayout.HORIZONTAL);footer.setGravity(Gravity.CENTER_VERTICAL);footer.setPadding(0,dp(8),0,0);
    TextView send=pulseButton("SEND COMMAND");TextView close=pulseButton("CLOSE");LinearLayout.LayoutParams half=new LinearLayout.LayoutParams(0,dp(40),1);half.setMargins(dp(2),0,dp(2),0);footer.addView(send,half);footer.addView(close,half);card.addView(footer);
    send.setOnClickListener(v->{String value=command.getText()==null?"":command.getText().toString().trim();if(value.isEmpty()){command.setError("Enter a command first");return;}launchPulseAction("pulse-command",value);});close.setOnClickListener(v->removePulsePanel());
    pulsePanel=card;pulsePanelLp=new WindowManager.LayoutParams(Math.min(dp(340),getResources().getDisplayMetrics().widthPixels-dp(24)),WindowManager.LayoutParams.WRAP_CONTENT,Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN|WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,PixelFormat.TRANSLUCENT);
    pulsePanelLp.gravity=Gravity.TOP|Gravity.CENTER_HORIZONTAL;pulsePanelLp.y=dp(92);pulsePanelLp.softInputMode=WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE;
    try{wm.addView(pulsePanel,pulsePanelLp);}catch(Exception e){pulsePanel=null;pulsePanelLp=null;}
  }
  void removePulsePanel(){if(wm!=null&&pulsePanel!=null){try{wm.removeView(pulsePanel);}catch(Exception ignored){}pulsePanel=null;pulsePanelLp=null;}}
  void showCapturePrompt(){
    if(capturePrompt!=null)return;
    if(!Settings.canDrawOverlays(this)){openCompanion("capture-screen");return;}
    TextView ok=new TextView(this);ok.setText("OK");ok.setTextColor(Color.BLACK);ok.setTextSize(13);ok.setTypeface(null,android.graphics.Typeface.BOLD);ok.setGravity(Gravity.CENTER);
    GradientDrawable bg=new GradientDrawable();bg.setColor(Color.WHITE);bg.setCornerRadius(dp(12));bg.setStroke(dp(1),Color.rgb(35,35,35));ok.setBackground(bg);ok.setElevation(dp(10));ok.setContentDescription("Tap OK to capture the screen currently visible behind Bosley.");
    capturePrompt=ok;
    capturePromptLp=new WindowManager.LayoutParams(dp(72),dp(42),Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,PixelFormat.TRANSLUCENT);
    capturePromptLp.gravity=Gravity.TOP|Gravity.END;capturePromptLp.x=dp(18);capturePromptLp.y=dp(132);
    ok.setOnClickListener(v->{removeCapturePrompt();openCompanion("capture-screen");});
    try{wm.addView(capturePrompt,capturePromptLp);}catch(Exception e){capturePrompt=null;}
  }
  void removeCapturePrompt(){if(wm!=null&&capturePrompt!=null){try{wm.removeView(capturePrompt);}catch(Exception ignored){}capturePrompt=null;}}
  void showBulb(){
    if(bulb!=null){scheduleBulbHide();return;}
    View writingBulb=new View(this){
      final Paint iconPaint=new Paint(Paint.ANTI_ALIAS_FLAG);
      @Override protected void onDraw(Canvas canvas){
        super.onDraw(canvas);
        float scale=Math.min(getWidth(),getHeight())/40f;
        canvas.save();canvas.translate((getWidth()-40f*scale)/2f,(getHeight()-40f*scale)/2f);canvas.scale(scale,scale);
        Path bulbPath=new Path();bulbPath.moveTo(12,22);bulbPath.cubicTo(5,14,10,4,20,4);bulbPath.cubicTo(30,4,35,14,28,22);bulbPath.cubicTo(26,24,25,26,25,28);bulbPath.lineTo(15,28);bulbPath.cubicTo(15,26,14,24,12,22);bulbPath.close();
        iconPaint.setStyle(Paint.Style.FILL);iconPaint.setColor(Color.WHITE);canvas.drawPath(bulbPath,iconPaint);
        iconPaint.setStyle(Paint.Style.STROKE);iconPaint.setStrokeWidth(1.8f);iconPaint.setStrokeCap(Paint.Cap.ROUND);iconPaint.setStrokeJoin(Paint.Join.ROUND);iconPaint.setColor(Color.BLACK);canvas.drawPath(bulbPath,iconPaint);
        iconPaint.setStrokeWidth(1.6f);canvas.drawLine(15,31,25,31,iconPaint);canvas.drawLine(16,34,24,34,iconPaint);canvas.drawLine(20,0,20,2,iconPaint);canvas.drawLine(5,7,7,9,iconPaint);canvas.drawLine(33,7,35,5,iconPaint);
        canvas.restore();
      }
    };
    writingBulb.setContentDescription("Bosley Writing and Ideas. Tap to open the compact writing assistant card.");
    GradientDrawable bulbBg=new GradientDrawable();bulbBg.setColor(Color.WHITE);bulbBg.setShape(GradientDrawable.OVAL);bulbBg.setStroke(dp(1),Color.rgb(20,20,20));writingBulb.setBackground(bulbBg);
    writingBulb.setElevation(dp(8));bulb=writingBulb;
    bulbLp=new WindowManager.LayoutParams(dp(40),dp(40),Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,PixelFormat.TRANSLUCENT);
    bulbLp.gravity=Gravity.TOP|Gravity.START;DisplayMetrics bulbScreen=new DisplayMetrics();wm.getDefaultDisplay().getRealMetrics(bulbScreen);int ghostX=lp!=null?lp.x:dp(12),ghostY=lp!=null?lp.y:dp(72),ghostSize=dp(44),bulbSize=dp(40);bulbLp.x=Math.max(0,Math.min(bulbScreen.widthPixels-bulbSize,ghostX+(ghostSize-bulbSize)/2));bulbLp.y=Math.max(dp(24),Math.min(bulbScreen.heightPixels-bulbSize,ghostY+ghostSize+dp(8)));
    writingBulb.setOnTouchListener(new View.OnTouchListener(){float downX,downY;int startX,startY;boolean dragged;@Override public boolean onTouch(View v,android.view.MotionEvent e){switch(e.getActionMasked()){case android.view.MotionEvent.ACTION_DOWN:downX=e.getRawX();downY=e.getRawY();startX=bulbLp.x;startY=bulbLp.y;dragged=false;return true;case android.view.MotionEvent.ACTION_MOVE:int dx=(int)(e.getRawX()-downX),dy=(int)(e.getRawY()-downY);if(Math.abs(dx)+Math.abs(dy)>dp(7))dragged=true;if(dragged){DisplayMetrics dm=new DisplayMetrics();wm.getDefaultDisplay().getRealMetrics(dm);bulbLp.x=Math.max(0,Math.min(dm.widthPixels-dp(40),startX+dx));bulbLp.y=Math.max(dp(24),Math.min(dm.heightPixels-dp(40),startY+dy));try{wm.updateViewLayout(bulb,bulbLp);}catch(Exception ignored){}}return true;case android.view.MotionEvent.ACTION_UP:if(!dragged){bulbInUse=true;bulbHandler.removeCallbacks(hideBulbTask);hideBulb();showWritingCardOverlay();}return true;case android.view.MotionEvent.ACTION_CANCEL:return true;default:return true;}}});
    try{wm.addView(bulb,bulbLp);}catch(Exception e){bulb=null;}
    scheduleBulbHide();
  }
  View writingCardOverlay; WindowManager.LayoutParams writingCardLp;
  void showWritingCardOverlay(){
    if(writingCardOverlay!=null)return;
    android.webkit.WebView web=new android.webkit.WebView(this);
    web.setBackgroundColor(Color.TRANSPARENT);
    android.webkit.WebSettings settings=web.getSettings();settings.setJavaScriptEnabled(true);settings.setDomStorageEnabled(true);settings.setDatabaseEnabled(true);settings.setAllowFileAccess(false);settings.setAllowContentAccess(false);settings.setLoadsImagesAutomatically(true);
    web.setWebViewClient(new android.webkit.WebViewClient(){
      android.webkit.WebResourceResponse localAsset(String rawUrl){
        try{
          android.net.Uri uri=android.net.Uri.parse(rawUrl);
          if(!"https".equals(uri.getScheme())||!"localhost".equals(uri.getHost()))return null;
          String path=uri.getPath();
          if(path==null||!path.startsWith("/public/"))return null;
          String assetPath=path.substring(1);
          String mime=android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(android.webkit.MimeTypeMap.getFileExtensionFromUrl(assetPath));
          if(mime==null){String lower=assetPath.toLowerCase(java.util.Locale.ROOT);mime=lower.endsWith(".js")?"application/javascript":(lower.endsWith(".json")?"application/json":(lower.endsWith(".svg")?"image/svg+xml":"application/octet-stream"));}
          return new android.webkit.WebResourceResponse(mime,"UTF-8",getAssets().open(assetPath));
        }catch(Exception ignored){return null;}
      }
      boolean route(String url,android.webkit.WebView view){
        if("bosley://close-card".equals(url)){removeWritingCardOverlay();return true;}
        if("bosley://paste".equals(url)){
          String value="";
          try{android.content.ClipboardManager cm=(android.content.ClipboardManager)getSystemService(CLIPBOARD_SERVICE);if(cm!=null&&cm.hasPrimaryClip()){ClipData clip=cm.getPrimaryClip();if(clip!=null&&clip.getItemCount()>0){CharSequence v=clip.getItemAt(0).coerceToText(BosleyOverlayService.this);if(v!=null)value=v.toString().substring(0,Math.min(6000,v.length()));}}}catch(Exception ignored){}
          view.evaluateJavascript("window.BosleySetClipboardText("+org.json.JSONObject.quote(value)+")",null);return true;
        }
        return !url.startsWith("https://localhost/");
      }
      @Override public android.webkit.WebResourceResponse shouldInterceptRequest(android.webkit.WebView view,android.webkit.WebResourceRequest request){return localAsset(request.getUrl().toString());}
      @Override public android.webkit.WebResourceResponse shouldInterceptRequest(android.webkit.WebView view,String url){return localAsset(url);}
      @Override public boolean shouldOverrideUrlLoading(android.webkit.WebView view,android.webkit.WebResourceRequest request){return route(request.getUrl().toString(),view);}
      @Override public boolean shouldOverrideUrlLoading(android.webkit.WebView view,String url){return route(url,view);}
    });
    writingCardOverlay=web;
    writingCardLp=new WindowManager.LayoutParams(dp(292),dp(520),Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN|WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,PixelFormat.TRANSLUCENT);
    writingCardLp.gravity=Gravity.TOP|Gravity.START;DisplayMetrics dm=new DisplayMetrics();wm.getDefaultDisplay().getRealMetrics(dm);writingCardLp.x=Math.max(dp(6),(dm.widthPixels-dp(292))/2);writingCardLp.y=Math.max(dp(36),(int)(dm.heightPixels*.16f));writingCardLp.softInputMode=WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE;
    web.setOnTouchListener(new View.OnTouchListener(){float sx,sy;int ox,oy;public boolean onTouch(View v,MotionEvent e){if(e.getAction()==MotionEvent.ACTION_DOWN){sx=e.getRawX();sy=e.getRawY();ox=writingCardLp.x;oy=writingCardLp.y;return false;}if(e.getAction()==MotionEvent.ACTION_MOVE&&Math.abs(e.getRawY()-sy)>dp(28)){writingCardLp.x=Math.max(0,Math.min(dm.widthPixels-dp(292),ox+(int)(e.getRawX()-sx)));writingCardLp.y=Math.max(0,Math.min(dm.heightPixels-dp(160),oy+(int)(e.getRawY()-sy)));try{wm.updateViewLayout(writingCardOverlay,writingCardLp);}catch(Exception ignored){}return true;}return false;}});
    try{
      wm.addView(writingCardOverlay,writingCardLp);
      // Load the packaged app through the same https://localhost origin as Capacitor.
      // This preserves account-scoped Supabase WebView storage and serves relative assets.
      web.loadUrl("https://localhost/public/index.html?bosleyWritingCard=1");
    }catch(Exception e){removeWritingCardOverlay();Toast.makeText(this,"Bosley Writing & Ideas could not open. Open the main app and try again.",Toast.LENGTH_LONG).show();}
  }
  void removeWritingCardOverlay(){if(wm!=null&&writingCardOverlay!=null){try{wm.removeView(writingCardOverlay);}catch(Exception ignored){}if(writingCardOverlay instanceof android.webkit.WebView)((android.webkit.WebView)writingCardOverlay).destroy();writingCardOverlay=null;}}
  void scheduleBulbHide(){bulbHandler.removeCallbacks(hideBulbTask);if(!bulbInUse&&bulb!=null)bulbHandler.postDelayed(hideBulbTask,5000);}
  void hideBulb(){bulbHandler.removeCallbacks(hideBulbTask);if(wm!=null&&bulb!=null){try{wm.removeView(bulb);}catch(Exception ignored){}bulb=null;}}
  void openCompanion(String action){Intent a=new Intent(BosleyOverlayService.this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP);a.putExtra("bosley_quick_action",action);startActivity(a);}
  void showGuide(){
    removeGuide();
    final android.util.DisplayMetrics metrics=getResources().getDisplayMetrics();
    final int width=metrics.widthPixels,height=metrics.heightPixels;
    guideLine=new View(this){final Paint paint=new Paint(3);@Override protected void onDraw(Canvas canvas){super.onDraw(canvas);float sx=width*.5f,sy=height-dp(42),tx=guideTargetX*width,ty=guideTargetY*height;paint.setStyle(Paint.Style.STROKE);Path p=new Path();p.moveTo(sx,sy);p.cubicTo(sx,sy-dp(120),tx-dp(80),ty+dp(80),tx,ty);paint.setColor(Color.BLACK);paint.setStrokeWidth(dp(6));paint.setPathEffect(new DashPathEffect(new float[]{dp(7),dp(8)},(System.currentTimeMillis()/45f)%30));canvas.drawPath(p,paint);paint.setColor(Color.WHITE);paint.setStrokeWidth(dp(2));paint.setPathEffect(new DashPathEffect(new float[]{dp(7),dp(8)},(System.currentTimeMillis()/45f)%30));canvas.drawPath(p,paint);paint.setStyle(Paint.Style.FILL);paint.setPathEffect(null);paint.setColor(Color.BLACK);canvas.drawCircle(tx,ty,dp(9),paint);paint.setColor(Color.WHITE);canvas.drawCircle(tx,ty,dp(6),paint);postInvalidateDelayed(40);}};
    guideLineLp=new WindowManager.LayoutParams(WindowManager.LayoutParams.MATCH_PARENT,WindowManager.LayoutParams.MATCH_PARENT,Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE|WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN|WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,PixelFormat.TRANSLUCENT);
    guideLineLp.gravity=Gravity.TOP|Gravity.START;
    try{wm.addView(guideLine,guideLineLp);}catch(Exception e){guideLine=null;return;}
    TextView target=new TextView(this);target.setText("•");target.setTextColor(Color.BLACK);target.setTextSize(30);target.setGravity(Gravity.CENTER);target.setBackground(circleTarget());target.setElevation(dp(10));guideTarget=target;
    guideTargetLp=new WindowManager.LayoutParams(dp(42),dp(42),Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL|WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,PixelFormat.TRANSLUCENT);
    guideTargetLp.gravity=Gravity.TOP|Gravity.START;guideTargetLp.x=(int)(width*guideTargetX)-dp(21);guideTargetLp.y=(int)(height*guideTargetY)-dp(21);
    // Target is fixed in place; no drag gesture is registered.
    try{wm.addView(guideTarget,guideTargetLp);}catch(Exception e){guideTarget=null;}
    LinearLayout card=new LinearLayout(this);card.setOrientation(LinearLayout.VERTICAL);card.setPadding(dp(10),dp(8),dp(10),dp(8));card.setElevation(dp(12));
    GradientDrawable bg=new GradientDrawable();bg.setColor(Color.rgb(8,8,8));bg.setCornerRadius(dp(12));bg.setStroke(dp(1),Color.LTGRAY);card.setBackground(bg);
    TextView title=new TextView(this);title.setText("BOSLEY GUIDE");title.setTextColor(Color.WHITE);title.setTextSize(11);title.setTypeface(null,android.graphics.Typeface.BOLD);title.setPadding(0,0,0,dp(2));card.addView(title);
    TextView body=new TextView(this);body.setText(guideInstruction+"\nUse Find target to locate a matching visible control. Bosley does not click or type.");body.setTextColor(Color.LTGRAY);body.setTextSize(11);LinearLayout.LayoutParams bp=new LinearLayout.LayoutParams(-1,-2);bp.topMargin=dp(4);card.addView(body,bp);guideStatusView=body;
    TextView findStatus=new TextView(this);findStatus.setText("Find target is not included in this direct-install build.");findStatus.setTextColor(Color.LTGRAY);findStatus.setTextSize(11);LinearLayout.LayoutParams fp=new LinearLayout.LayoutParams(-1,dp(36));fp.topMargin=dp(3);card.addView(findStatus,fp);
    Button stop=new Button(this);stop.setText("Stop");stop.setTextColor(Color.WHITE);stop.setOnClickListener(v->removeGuide());LinearLayout.LayoutParams sp=new LinearLayout.LayoutParams(-1,dp(36));sp.topMargin=dp(2);card.addView(stop,sp);
    guideCard=card;guideCardLp=new WindowManager.LayoutParams(dp(250),WindowManager.LayoutParams.WRAP_CONTENT,Build.VERSION.SDK_INT>=26?WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY:WindowManager.LayoutParams.TYPE_PHONE,WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,PixelFormat.TRANSLUCENT);guideCardLp.gravity=Gravity.TOP|Gravity.START;guideCardLp.x=dp(12);guideCardLp.y=dp(64);
    // Guide card remains in its default position; no drag listener.
    try{wm.addView(guideCard,guideCardLp);}catch(Exception e){guideCard=null;removeGuide();}
  }
  GradientDrawable circleTarget(){GradientDrawable d=new GradientDrawable();d.setShape(GradientDrawable.OVAL);d.setColor(Color.WHITE);d.setStroke(dp(3),Color.BLACK);return d;}
  void updateGuideTarget(Intent result){if(!result.getBooleanExtra("found",false)){if(guideStatusView!=null)guideStatusView.setText("No matching control found. Keep the target app visible and try a more specific instruction.");return;}guideTargetX=Math.max(0f,Math.min(1f,result.getFloatExtra("x",guideTargetX)));guideTargetY=Math.max(0f,Math.min(1f,result.getFloatExtra("y",guideTargetY)));guideTargetLabel=result.getStringExtra("label")!=null?result.getStringExtra("label"):"matching control";if(guideTarget!=null&&guideTargetLp!=null){DisplayMetrics dm=getResources().getDisplayMetrics();guideTargetLp.x=Math.max(0,(int)(dm.widthPixels*guideTargetX)-dp(21));guideTargetLp.y=Math.max(0,(int)(dm.heightPixels*guideTargetY)-dp(21));try{wm.updateViewLayout(guideTarget,guideTargetLp);}catch(Exception ignored){}}if(guideLine!=null)guideLine.invalidate();if(guideStatusView!=null)guideStatusView.setText("Target found: "+guideTargetLabel+". Visual guidance only; Bosley will not click or type.");}
  void removeGuide(){guideStatusView=null;if(wm!=null&&guideTarget!=null){try{wm.removeView(guideTarget);}catch(Exception ignored){}guideTarget=null;}if(wm!=null&&guideLine!=null){try{wm.removeView(guideLine);}catch(Exception ignored){}guideLine=null;}if(wm!=null&&guideCard!=null){try{wm.removeView(guideCard);}catch(Exception ignored){}guideCard=null;}}
  void removeBar(){hideBulb();removeWritingCardOverlay();if(wm!=null&&bar!=null){try{wm.removeView(bar);}catch(Exception ignored){}bar=null;}}
  int dp(float v){return (int)(v*getResources().getDisplayMetrics().density+.5f);}
  @Override public void onDestroy(){removeBar();removeWritingCardOverlay();removeGuide();super.onDestroy();}
  @Override public android.os.IBinder onBind(Intent i){return null;}
}''')
(src / "BosleyTargetAccessibilityService.java").write_text(r'''package com.bosley.companion;
import android.accessibilityservice.AccessibilityService;
import android.content.*;
import android.graphics.Rect;
import android.os.Build;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;
import java.util.*;
import java.util.regex.*;

public class BosleyTargetAccessibilityService extends AccessibilityService {
  static final String FIND="com.bosley.companion.FIND_GUIDE_TARGET";
  static volatile BosleyTargetAccessibilityService activeService;
  public static void readFocusedText(java.util.function.Consumer<String> callback){
    BosleyTargetAccessibilityService service=activeService;
    if(service==null){callback.accept(null);return;}
    new android.os.Handler(android.os.Looper.getMainLooper()).post(()->{
      String result=null;
      try{
        for(AccessibilityWindowInfo window:service.getWindows()){
          AccessibilityNodeInfo root=window.getRoot();if(root==null)continue;
          try{
            CharSequence packageName=root.getPackageName();
            if(service.getPackageName().contentEquals(packageName==null?"":packageName))continue;
            AccessibilityNodeInfo field=root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
            if(field==null)continue;
            try{
              if(field.isPassword()||!field.isEditable())continue;
              CharSequence value=field.getText();
              if(value!=null&&value.length()>0)result=value.toString().substring(0,Math.min(6000,value.length()));
            }finally{field.recycle();}
          }finally{root.recycle();}
          if(result!=null)break;
        }
      }catch(Exception ignored){}
      callback.accept(result);
    });
  }
  BroadcastReceiver receiver;
  @Override protected void onServiceConnected(){
    super.onServiceConnected();
    activeService=this;
    receiver=new BroadcastReceiver(){@Override public void onReceive(Context c,Intent i){if(FIND.equals(i.getAction()))findTarget(i.getStringExtra("task"));}};
    if(Build.VERSION.SDK_INT>=33)registerReceiver(receiver,new IntentFilter(FIND),Context.RECEIVER_NOT_EXPORTED);
    else registerReceiver(receiver,new IntentFilter(FIND));
  }
  @Override public void onAccessibilityEvent(android.view.accessibility.AccessibilityEvent event){}
  @Override public void onInterrupt(){}
  void findTarget(String task){
    Set<String> words=new HashSet<>();
    Matcher m=Pattern.compile("[a-zA-Z0-9]{3,}").matcher((task==null?"":task).toLowerCase(Locale.ROOT));
    Set<String> stop=new HashSet<>(Arrays.asList("the","and","for","with","from","this","that","into","your","open","find","click","tap","guide","task","screen","app","please","then","have","where","relevant","complete","action","before","leaving","goal"));
    while(m.find()){String word=m.group();if(!stop.contains(word))words.add(word);}
    int bestScore=0;Rect bestBounds=null;String bestLabel="matching control";
    try{
      for(AccessibilityWindowInfo window:getWindows()){
        AccessibilityNodeInfo root=window.getRoot();if(root==null)continue;
        try{
          if(getPackageName().equals(String.valueOf(root.getPackageName())))continue;
          ArrayDeque<AccessibilityNodeInfo> stack=new ArrayDeque<>();stack.push(root);
          while(!stack.isEmpty()){
            AccessibilityNodeInfo node=stack.pop();if(node==null)continue;
            CharSequence a=node.getText(),b=node.getContentDescription(),c=node.getViewIdResourceName();
            String label=((a==null?"":a.toString())+" "+(b==null?"":b.toString())+" "+(c==null?"":c.toString().replace('_',' '))).toLowerCase(Locale.ROOT);
            int score=0;for(String word:words)if(label.contains(word))score+=word.length()>=6?3:2;
            if(score>bestScore&&(node.isClickable()||node.isFocusable()||node.isEditable()||node.isCheckable())){
              Rect bounds=new Rect();node.getBoundsInScreen(bounds);if(bounds.width()>0&&bounds.height()>0){bestScore=score;bestBounds=bounds;bestLabel=label.trim();}
            }
            for(int n=node.getChildCount()-1;n>=0;n--){AccessibilityNodeInfo child=node.getChild(n);if(child!=null)stack.push(child);}
            node.recycle();
          }
        }finally{root.recycle();}
      }
    }catch(Exception ignored){}
    Intent result=new Intent(BosleyOverlayService.ACTION_TARGET);result.setPackage(getPackageName());
    if(bestBounds==null||bestScore<2){result.putExtra("found",false);}
    else {android.util.DisplayMetrics dm=getResources().getDisplayMetrics();result.putExtra("found",true);result.putExtra("label",bestLabel.length()>100?bestLabel.substring(0,100):bestLabel);result.putExtra("x",Math.max(0,Math.min(1f,((bestBounds.left+bestBounds.right)/2f)/dm.widthPixels)));result.putExtra("y",Math.max(0,Math.min(1f,((bestBounds.top+bestBounds.bottom)/2f)/dm.heightPixels)));}
    if(Build.VERSION.SDK_INT>=26)getApplicationContext().startForegroundService(result);else startService(result);
  }
  @Override public void onDestroy(){activeService=null;if(receiver!=null){try{unregisterReceiver(receiver);}catch(Exception ignored){}}super.onDestroy();}
}''')



(src / "BosleyOverlayPlugin.java").write_text(r'''package com.bosley.companion;
import android.content.Intent;
import android.content.ClipboardManager;
import android.content.ClipData;
import android.net.Uri;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.util.Base64;
import android.util.DisplayMetrics;
import android.view.WindowManager;
import androidx.activity.result.ActivityResult;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import com.getcapacitor.*;
import com.getcapacitor.annotation.*;
@CapacitorPlugin(name="BosleyOverlay", permissions={@Permission(alias="microphone", strings={android.Manifest.permission.RECORD_AUDIO}), @Permission(alias="notifications", strings={android.Manifest.permission.POST_NOTIFICATIONS})})
public class BosleyOverlayPlugin extends Plugin {
  // Clipboard handoff is invoked only by the user's explicit Universal Input buttons.
  // Android may restrict reads while Bosley is backgrounded; no background polling occurs.
  @PluginMethod public void readClipboard(PluginCall call){
    ClipboardManager manager=(ClipboardManager)getContext().getSystemService(android.content.Context.CLIPBOARD_SERVICE);
    String value="";
    if(manager!=null&&manager.hasPrimaryClip()&&manager.getPrimaryClip()!=null&&manager.getPrimaryClip().getItemCount()>0){
      CharSequence text=manager.getPrimaryClip().getItemAt(0).coerceToText(getContext());
      if(text!=null)value=text.toString();
    }
    if(value.length()>12000)value=value.substring(0,12000);
    JSObject result=new JSObject();result.put("text",value);call.resolve(result);
  }
  @PluginMethod public void showKeyboardPicker(PluginCall call){
    try{((android.view.inputmethod.InputMethodManager)getContext().getSystemService(android.content.Context.INPUT_METHOD_SERVICE)).showInputMethodPicker();call.resolve();}
    catch(Exception e){call.reject("Could not open keyboard picker.",e);}
  }
  @PluginMethod public void writeClipboard(PluginCall call){
    String value=call.getString("text","");
    if(value==null||value.trim().isEmpty()||value.length()>12000){call.reject("Clipboard text must contain between 1 and 12000 characters.");return;}
    ClipboardManager manager=(ClipboardManager)getContext().getSystemService(android.content.Context.CLIPBOARD_SERVICE);
    if(manager==null){call.reject("Clipboard is unavailable.");return;}
    manager.setPrimaryClip(ClipData.newPlainText("Bosley Universal Input",value));
    call.resolve();
  }
  @PluginMethod public void setWritingBulbActive(PluginCall call){boolean active=call.getBoolean("active",false);Intent intent=new Intent(getContext(),BosleyOverlayService.class).setAction(active?BosleyOverlayService.ACTION_BULB_ACTIVE:BosleyOverlayService.ACTION_BULB_IDLE);if(Build.VERSION.SDK_INT>=26)getContext().startForegroundService(intent);else getContext().startService(intent);call.resolve();}
  @PluginMethod public void showScreenCapturePrompt(PluginCall call){Intent intent=new Intent(getContext(),BosleyOverlayService.class).setAction(BosleyOverlayService.ACTION_CAPTURE_PROMPT);if(Build.VERSION.SDK_INT>=26)getContext().startForegroundService(intent);else getContext().startService(intent);call.resolve();}
  private android.speech.tts.TextToSpeech bosleyTts;
  private boolean bosleyTtsReady=false;
  private MediaProjection activeProjection;
  private VirtualDisplay captureDisplay;
  private ImageReader captureReader;
  private final Handler captureHandler=new Handler(Looper.getMainLooper());
  @PluginMethod public void speakText(PluginCall call){
    String text=call.getString("text","");
    String profile=call.getString("profile","warm");
    if(text==null||text.trim().isEmpty()){call.resolve();return;}
    if(text.length()>5000)text=text.substring(0,5000);
    final String utterance=text;
    try{
      if(bosleyTts==null){
        bosleyTts=new android.speech.tts.TextToSpeech(getContext(),status->{
          bosleyTtsReady=status==android.speech.tts.TextToSpeech.SUCCESS;
          if(bosleyTtsReady){
            int lang=bosleyTts.setLanguage(java.util.Locale.UK);
            if(lang==android.speech.tts.TextToSpeech.LANG_MISSING_DATA||lang==android.speech.tts.TextToSpeech.LANG_NOT_SUPPORTED)bosleyTts.setLanguage(java.util.Locale.getDefault());
            bosleyTts.setSpeechRate("jarvis".equals(profile)?0.9f:("warm".equals(profile)?0.96f:1.0f));
            bosleyTts.setPitch("jarvis".equals(profile)?0.78f:("warm".equals(profile)?1.04f:1.0f));
            bosleyTts.speak(utterance,android.speech.tts.TextToSpeech.QUEUE_FLUSH,null,"bosley-"+System.currentTimeMillis());
          }
        });
        JSObject r=new JSObject();r.put("queued",true);call.resolve(r);return;
      }
      if(!bosleyTtsReady){JSObject r=new JSObject();r.put("queued",false);r.put("reason","Android speech engine is still starting");call.resolve(r);return;}
      bosleyTts.setSpeechRate("jarvis".equals(profile)?0.9f:("warm".equals(profile)?0.96f:1.0f));
      bosleyTts.setPitch("jarvis".equals(profile)?0.78f:("warm".equals(profile)?1.04f:1.0f));
      bosleyTts.speak(utterance,android.speech.tts.TextToSpeech.QUEUE_FLUSH,null,"bosley-"+System.currentTimeMillis());
      JSObject r=new JSObject();r.put("queued",true);call.resolve(r);
    }catch(Exception e){call.reject("Android text-to-speech failed. Check that a text-to-speech engine is installed.",e);}
  }
  @PluginMethod public void stopSpeaking(PluginCall call){
    try{if(bosleyTts!=null)bosleyTts.stop();}catch(Exception ignored){}
    call.resolve();
  }
  @PluginMethod public void startNativeSpeechRecognition(PluginCall call){
    Intent speech=new Intent(android.speech.RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
    speech.putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE_MODEL,android.speech.RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
    speech.putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE,java.util.Locale.getDefault().toLanguageTag());
    speech.putExtra(android.speech.RecognizerIntent.EXTRA_PROMPT,"Speak to Bosley");
    try{startActivityForResult(call,speech,"nativeSpeechRecognitionResult");}
    catch(Exception e){call.reject("Android speech recognition is unavailable. Enable a speech recognition service, then try again.",e);}
  }
  @ActivityCallback private void nativeSpeechRecognitionResult(PluginCall call,ActivityResult result){
    JSObject response=new JSObject();
    if(result.getResultCode()==android.app.Activity.RESULT_OK&&result.getData()!=null){
      java.util.ArrayList<String> matches=result.getData().getStringArrayListExtra(android.speech.RecognizerIntent.EXTRA_RESULTS);
      response.put("text",matches!=null&&!matches.isEmpty()?matches.get(0):"");
    }else response.put("text","");
    call.resolve(response);
  }
  @PluginMethod public void requestScreenCapture(PluginCall call){
    if(Build.VERSION.SDK_INT<21){call.reject("Screen capture requires Android 5.0 or newer.");return;}
    MediaProjectionManager manager=(MediaProjectionManager)getContext().getSystemService(android.content.Context.MEDIA_PROJECTION_SERVICE);
    if(manager==null){call.reject("Android screen-capture service is unavailable.");return;}
    try{startActivityForResult(call,manager.createScreenCaptureIntent(),"screenCapturePermissionResult");}
    catch(Exception e){call.reject("Could not open Android's screen-capture permission prompt.",e);}
  }
  @ActivityCallback private void screenCapturePermissionResult(PluginCall call,ActivityResult result){
    if(result.getResultCode()!=android.app.Activity.RESULT_OK||result.getData()==null){call.resolve(new JSObject().put("cancelled",true));return;}
    try{
      Intent foreground=new Intent(getContext(),BosleyOverlayService.class).setAction(BosleyOverlayService.ACTION_CAPTURE_START);
      if(Build.VERSION.SDK_INT>=26)getContext().startForegroundService(foreground);else getContext().startService(foreground);
      getActivity().runOnUiThread(()->getActivity().moveTaskToBack(true));
      captureHandler.postDelayed(()->{
        try{
          MediaProjectionManager manager=(MediaProjectionManager)getContext().getSystemService(android.content.Context.MEDIA_PROJECTION_SERVICE);
          activeProjection=manager.getMediaProjection(result.getResultCode(),result.getData());
          if(activeProjection==null)throw new IllegalStateException("Android did not grant a screen-capture session.");
          WindowManager wm=(WindowManager)getContext().getSystemService(android.content.Context.WINDOW_SERVICE);
          DisplayMetrics metrics=new DisplayMetrics();wm.getDefaultDisplay().getRealMetrics(metrics);
          int width=Math.max(1,metrics.widthPixels),height=Math.max(1,metrics.heightPixels),density=metrics.densityDpi;
          captureReader=ImageReader.newInstance(width,height,PixelFormat.RGBA_8888,2);
          captureReader.setOnImageAvailableListener(reader->{
            Image image=null;Bitmap bitmap=null;
            try{
              image=reader.acquireLatestImage();if(image==null)return;
              Image.Plane plane=image.getPlanes()[0];ByteBuffer buffer=plane.getBuffer();
              int pixelStride=plane.getPixelStride(),rowStride=plane.getRowStride(),rowPadding=rowStride-pixelStride*width;
              Bitmap padded=Bitmap.createBitmap(width+Math.max(0,rowPadding/pixelStride),height,Bitmap.Config.ARGB_8888);
              padded.copyPixelsFromBuffer(buffer);bitmap=Bitmap.createBitmap(padded,0,0,width,height);padded.recycle();
              int max=1280;if(Math.max(width,height)>max){float scale=(float)max/Math.max(width,height);Bitmap scaled=Bitmap.createScaledBitmap(bitmap,Math.max(1,Math.round(width*scale)),Math.max(1,Math.round(height*scale)),true);bitmap.recycle();bitmap=scaled;}
              ByteArrayOutputStream out=new ByteArrayOutputStream();bitmap.compress(Bitmap.CompressFormat.JPEG,82,out);
              JSObject response=new JSObject();response.put("ok",true);response.put("dataUrl","data:image/jpeg;base64,"+Base64.encodeToString(out.toByteArray(),Base64.NO_WRAP));
              cleanupScreenCapture();
              Intent returnToBosley=new Intent(getContext(),MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP);
              getContext().startActivity(returnToBosley);
              call.resolve(response);
            }catch(Exception e){cleanupScreenCapture();call.reject("Screen capture failed: "+String.valueOf(e.getMessage()),e);}
            finally{if(image!=null)image.close();if(bitmap!=null&&!bitmap.isRecycled())bitmap.recycle();}
          },captureHandler);
          activeProjection.registerCallback(new MediaProjection.Callback(){@Override public void onStop(){cleanupScreenCapture();}},captureHandler);
          captureDisplay=activeProjection.createVirtualDisplay("BosleyScreenCapture",width,height,density,DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,captureReader.getSurface(),null,captureHandler);
          captureHandler.postDelayed(()->{if(captureReader!=null){cleanupScreenCapture();call.reject("Android did not provide a screen image in time. Please try again.");}},5000);
        }catch(Exception e){cleanupScreenCapture();call.reject("Could not capture the Android screen: "+String.valueOf(e.getMessage()),e);}
      },350);
    }catch(Exception e){cleanupScreenCapture();call.reject("Could not start Android screen capture: "+String.valueOf(e.getMessage()),e);}
  }
  private void cleanupScreenCapture(){
    if(captureDisplay!=null){try{captureDisplay.release();}catch(Exception ignored){}captureDisplay=null;}
    if(captureReader!=null){try{captureReader.setOnImageAvailableListener(null,null);captureReader.close();}catch(Exception ignored){}captureReader=null;}
    if(activeProjection!=null){try{activeProjection.stop();}catch(Exception ignored){}activeProjection=null;}
    try{Intent stop=new Intent(getContext(),BosleyOverlayService.class).setAction(BosleyOverlayService.ACTION_CAPTURE_STOP);if(Build.VERSION.SDK_INT>=26)getContext().startForegroundService(stop);else getContext().startService(stop);}catch(Exception ignored){}
  }
  @Override protected void handleOnDestroy(){cleanupScreenCapture();try{if(bosleyTts!=null)bosleyTts.shutdown();}catch(Exception ignored){}super.handleOnDestroy();}
  @PluginMethod public void requestMicrophonePermission(PluginCall call){
    if(getPermissionState("microphone")!=PermissionState.GRANTED){
      requestPermissionForAlias("microphone",call,"microphonePermissionCallback");return;
    }
    JSObject r=new JSObject();r.put("granted",true);call.resolve(r);
  }
  @PermissionCallback private void microphonePermissionCallback(PluginCall call){
    boolean granted=getPermissionState("microphone")==PermissionState.GRANTED;
    JSObject r=new JSObject();r.put("granted",granted);
    if(granted)call.resolve(r);else call.reject("Microphone permission was not granted. Allow microphone access in Android app settings.");
  }
  @PluginMethod public void requestNotificationPermission(PluginCall call){
    if(Build.VERSION.SDK_INT<33||getPermissionState("notifications")==PermissionState.GRANTED){
      JSObject r=new JSObject();r.put("granted",true);r.put("required",false);call.resolve(r);return;
    }
    requestPermissionForAlias("notifications",call,"notificationPermissionCallback");
  }
  @PermissionCallback private void notificationPermissionCallback(PluginCall call){
    boolean granted=Build.VERSION.SDK_INT<33||getPermissionState("notifications")==PermissionState.GRANTED;
    JSObject r=new JSObject();r.put("granted",granted);r.put("required",false);call.resolve(r);
  }
  @PluginMethod public void requestPermission(PluginCall call){
    if(Build.VERSION.SDK_INT>=23&&!Settings.canDrawOverlays(getContext())){
      Intent i=new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:"+getContext().getPackageName()));
      startActivityForResult(call,i,"overlayPermissionResult");return;
    }
    JSObject r=new JSObject();r.put("granted",true);call.resolve(r);
  }
  @ActivityCallback private void overlayPermissionResult(PluginCall call,ActivityResult result){
    JSObject r=new JSObject();r.put("granted",Build.VERSION.SDK_INT<23||Settings.canDrawOverlays(getContext()));call.resolve(r);
  }
  @PluginMethod public void show(PluginCall call){
    if(Build.VERSION.SDK_INT>=23&&!Settings.canDrawOverlays(getContext())){call.reject("Overlay permission is required. Tap Enable floating widget and allow display over other apps.");return;}
    Intent i=styledIntent(call,BosleyOverlayService.ACTION_SHOW);
    startOverlayService(i);
    JSObject r=new JSObject();r.put("visible",true);call.resolve(r);
  }
  @PluginMethod public void showGuide(PluginCall call){
    if(Build.VERSION.SDK_INT>=23&&!Settings.canDrawOverlays(getContext())){call.reject("Enable Android display-over-other-apps permission first.");return;}
    JSObject p=call.getObject("payload",new JSObject());String instruction=p.getString("instruction","Follow the tether to the next step.");
    Intent i=new Intent(getContext(),BosleyOverlayService.class);i.setAction(BosleyOverlayService.ACTION_GUIDE);i.putExtra("instruction",instruction);startOverlayService(i);
    JSObject r=new JSObject();r.put("ok",true);r.put("state","native-overlay-requested");call.resolve(r);
  }
  @PluginMethod public void findGuideTarget(PluginCall call){
    String task=call.getString("task","");
    if(task==null||task.trim().isEmpty())task="Find the relevant control for the active Bosley guide.";
    String enabled=android.provider.Settings.Secure.getString(getContext().getContentResolver(),android.provider.Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
    if(enabled==null||!enabled.contains(getContext().getPackageName()+"/"+BosleyTargetAccessibilityService.class.getName())){
      call.reject("Enable Bosley visual guide in Android Accessibility settings, then try Check target again.");return;
    }
    Intent request=new Intent(BosleyTargetAccessibilityService.FIND);
    request.setPackage(getContext().getPackageName());request.putExtra("task",task.substring(0,500));
    getContext().sendBroadcast(request);
    JSObject result=new JSObject();result.put("ok",true);result.put("state","target-search-requested");call.resolve(result);
  }
  @PluginMethod public void stopGuide(PluginCall call){Intent i=new Intent(getContext(),BosleyOverlayService.class);i.setAction(BosleyOverlayService.ACTION_HIDE_GUIDE);startOverlayService(i);JSObject r=new JSObject();r.put("ok",true);call.resolve(r);}
  @PluginMethod public void openExternalUrl(PluginCall call){
    String raw=call.getString("url","");
    try{
      if(raw==null||raw.trim().isEmpty()||raw.length()>2048)throw new IllegalArgumentException("A valid external URL is required.");
      Uri uri=Uri.parse(raw.trim());
      String scheme=uri.getScheme();
      if(!"https".equalsIgnoreCase(scheme)&&!"mailto".equalsIgnoreCase(scheme)&&!"sms".equalsIgnoreCase(scheme)&&!"spotify".equalsIgnoreCase(scheme))throw new IllegalArgumentException("Only HTTPS, Spotify app, email and SMS composer links can be opened externally.");
      if("https".equalsIgnoreCase(scheme)&&(uri.getHost()==null||uri.getHost().isEmpty()))throw new IllegalArgumentException("The HTTPS link must include a host.");
      Intent intent=new Intent(Intent.ACTION_VIEW,uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
      if(intent.resolveActivity(getContext().getPackageManager())==null)throw new IllegalStateException("No installed browser or app can open this link.");
      getContext().startActivity(intent);
      JSObject result=new JSObject();result.put("ok",true);result.put("url",uri.toString());call.resolve(result);
    }catch(Exception e){call.reject("Could not open the external link: "+String.valueOf(e.getMessage()),e);}
  }
  @PluginMethod public void setAppearance(PluginCall call){
    Intent i=styledIntent(call,BosleyOverlayService.ACTION_STYLE);startOverlayService(i);JSObject r=new JSObject();r.put("ok",true);call.resolve(r);
  }
  private void startOverlayService(Intent intent){
    if(Build.VERSION.SDK_INT>=26)getContext().startForegroundService(intent);
    else getContext().startService(intent);
  }
  private Intent styledIntent(PluginCall call,String action){
    Intent i=new Intent(getContext(),BosleyOverlayService.class);i.setAction(action);
    JSObject p=call.getObject("payload",new JSObject());String size=p.getString("widgetSize","default"),edge=p.getString("widgetEdge","soft"),border=p.getString("widgetBorder","medium"),eyeShape=p.getString("eyeShape","pill"),eyeGap=p.getString("eyeGap","normal"),faceSize=p.getString("size","default");
    int w=44,h=44;int c="sharp".equals(edge)?18:("balanced".equals(edge)?20:22);int b="thin".equals(border)?1:("bold".equals(border)?3:2);int ew="compact".equals(faceSize)?8:("default".equals(faceSize)?9:11),eh="compact".equals(faceSize)?15:("default".equals(faceSize)?17:20);int gap="close".equals(eyeGap)?8:("wide".equals(eyeGap)?16:12);
    i.putExtra("widgetWidth",w);i.putExtra("widgetHeight",h);i.putExtra("cornerDp",c);i.putExtra("borderDp",b);i.putExtra("eyeWidth",ew);i.putExtra("eyeHeight",eh);i.putExtra("eyeGapDp",gap);i.putExtra("eyeShape",eyeShape);return i;
  }
  @PluginMethod public void hide(PluginCall call){Intent i=new Intent(getContext(),BosleyOverlayService.class);i.setAction(BosleyOverlayService.ACTION_HIDE);startOverlayService(i);JSObject r=new JSObject();r.put("visible",false);call.resolve(r);}
  @PluginMethod public void consumeLaunchAction(PluginCall call){
    android.content.Intent intent=getActivity().getIntent();
    String action=intent.getStringExtra("bosley_quick_action");
    String pulseCommand=intent.getStringExtra("bosley_pulse_command");
    intent.removeExtra("bosley_quick_action");
    CharSequence shared=intent.getCharSequenceExtra(android.content.Intent.EXTRA_PROCESS_TEXT);
    if(shared==null)shared=intent.getCharSequenceExtra(android.content.Intent.EXTRA_TEXT);
    String sharedText=shared==null?"":shared.toString().trim();
    String command=pulseCommand;
    intent.removeExtra("bosley_pulse_command");
    if(sharedText.length()>12000)sharedText=sharedText.substring(0,12000);
    intent.removeExtra(android.content.Intent.EXTRA_PROCESS_TEXT);
    intent.removeExtra(android.content.Intent.EXTRA_TEXT);
    // Keep the fallback expression valid Java and return an empty action when absent.
    JSObject r=new JSObject();r.put("action",action==null?"":action);r.put("sharedText",sharedText);r.put("command",command==null?"":command);call.resolve(r);
  }
  @PluginMethod public void status(PluginCall call){JSObject r=new JSObject();r.put("available",true);r.put("granted",Build.VERSION.SDK_INT<23||Settings.canDrawOverlays(getContext()));call.resolve(r);}
}''')

activity = src / "MainActivity.java"
if not activity.exists():
    raise SystemExit("Generated MainActivity.java not found at expected Capacitor package path")
a=activity.read_text()
if "BosleyOverlayPlugin" not in a:
    replacement = """public class MainActivity extends BridgeActivity {
  @Override protected void onNewIntent(android.content.Intent intent) {
    super.onNewIntent(intent);
    setIntent(intent);
    String action=intent.getStringExtra("bosley_quick_action");
    String pulseCommand=intent.getStringExtra("bosley_pulse_command");
    boolean hasSharedText=intent.getCharSequenceExtra(android.content.Intent.EXTRA_PROCESS_TEXT)!=null||intent.getCharSequenceExtra(android.content.Intent.EXTRA_TEXT)!=null;
    if((action!=null && ("panel".equals(action)||"voice".equals(action)||"writing".equals(action)||"writing-card".equals(action)||"capture-screen".equals(action)||"pulse-chat".equals(action)||"pulse-automation".equals(action)||"pulse-command".equals(action)||"pulse-resume".equals(action)))||pulseCommand!=null||hasSharedText){
      String js="window.dispatchEvent(new Event(String.fromCharCode(98,111,115,108,101,121,78,97,116,105,118,101,65,99,116,105,111,110)))";
      getBridge().getWebView().post(()->getBridge().getWebView().evaluateJavascript(js,null));
    }
  }
  @Override public void onCreate(android.os.Bundle savedInstanceState) {
    registerPlugin(BosleyOverlayPlugin.class);
    super.onCreate(savedInstanceState);
  }
}"""
    a,n=re.subn(r'public class MainActivity extends BridgeActivity \{\s*\}', lambda _: replacement, a)
    if n != 1:
        raise SystemExit("Could not safely add native overlay intent handoff to MainActivity")
    if "registerPlugin(BosleyOverlayPlugin.class)" not in a:
        raise SystemExit("Could not safely register native overlay plugin in MainActivity")
    if "String.fromCharCode(98,111,115,108,101,121,78,97,116,105,118,101,65,99,116,105,111,110)" not in replacement:
        raise SystemExit("Could not safely add the native floating widget tap event")
activity.write_text(a)
print("Installed native rounded floating widget service and Capacitor bridge.")
