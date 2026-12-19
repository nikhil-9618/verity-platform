# Retrofit / OkHttp
-dontwarn okhttp3.**
-dontwarn okio.**
-dontwarn retrofit2.**
-keepattributes Signature, InnerClasses, EnclosingMethod, RuntimeVisibleAnnotations, AnnotationDefault
-keepclasseswithmembers class * {
    @retrofit2.http.* <methods>;
}

# Moshi reflection adapters for API DTOs
-keep class com.yourorg.deepfake.data.api.** { *; }
-keep class kotlin.Metadata { *; }
-keepclassmembers class kotlin.Metadata {
    public <methods>;
}
-keepclasseswithmembers class * {
    @com.squareup.moshi.* <methods>;
}
-keep @com.squareup.moshi.JsonQualifier @interface *

# Room generated implementations are referenced by generated code.
-keep class * extends androidx.room.RoomDatabase { *; }

# TensorFlow Lite
-keep class org.tensorflow.lite.** { *; }
-dontwarn org.tensorflow.lite.**

# WorkManager worker instantiated by reflection.
-keep class com.yourorg.deepfake.data.work.** { *; }

# Strip debug logs from release builds.
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
}
