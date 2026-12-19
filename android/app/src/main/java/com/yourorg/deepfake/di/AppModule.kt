package com.yourorg.deepfake.di

import android.content.Context
import androidx.room.Room
import com.squareup.moshi.Moshi
import com.squareup.moshi.kotlin.reflect.KotlinJsonAdapterFactory
import com.yourorg.deepfake.BuildConfig
import com.yourorg.deepfake.data.api.AuthInterceptor
import com.yourorg.deepfake.data.api.DeepfakeApi
import com.yourorg.deepfake.data.api.EncryptedCookieJar
import com.yourorg.deepfake.data.api.SessionEvents
import com.yourorg.deepfake.data.api.TokenAuthenticator
import com.yourorg.deepfake.data.local.AppDatabase
import com.yourorg.deepfake.data.local.CachedJobDao
import com.yourorg.deepfake.data.local.TokenStore
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.moshi.MoshiConverterFactory
import java.util.concurrent.TimeUnit
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
object AppModule {

    @Provides
    @Singleton
    fun provideContext(@ApplicationContext context: Context): Context = context

    @Provides
    @Singleton
    fun provideMoshi(): Moshi = Moshi.Builder().addLast(KotlinJsonAdapterFactory()).build()

    @Provides
    @Singleton
    fun provideSessionEvents(): SessionEvents = SessionEvents()

    @Provides
    @Singleton
    fun provideCookieJar(@ApplicationContext context: Context): EncryptedCookieJar = EncryptedCookieJar(context)

    @Provides
    @Singleton
    fun provideOkHttpClient(
        tokenStore: TokenStore,
        cookieJar: EncryptedCookieJar,
        sessionEvents: SessionEvents,
        moshi: Moshi,
    ): OkHttpClient {
        val authenticator = TokenAuthenticator(tokenStore, cookieJar, sessionEvents, moshi, BuildConfig.API_BASE_URL)
        return OkHttpClient.Builder()
            .cookieJar(cookieJar)
            .addInterceptor(AuthInterceptor(tokenStore))
            .authenticator(authenticator)
            .connectTimeout(20, TimeUnit.SECONDS)
            .readTimeout(180, TimeUnit.SECONDS)
            .writeTimeout(300, TimeUnit.SECONDS)
            .callTimeout(0, TimeUnit.SECONDS)
            .retryOnConnectionFailure(false)
            .build()
    }

    @Provides
    @Singleton
    fun provideRetrofit(client: OkHttpClient, moshi: Moshi): Retrofit = Retrofit.Builder()
        .baseUrl(BuildConfig.API_BASE_URL)
        .client(client)
        .addConverterFactory(MoshiConverterFactory.create(moshi))
        .build()

    @Provides
    @Singleton
    fun provideApi(retrofit: Retrofit): DeepfakeApi = retrofit.create(DeepfakeApi::class.java)

    @Provides
    @Singleton
    fun provideDatabase(@ApplicationContext context: Context): AppDatabase = Room.databaseBuilder(
        context,
        AppDatabase::class.java,
        "deepfake_cache.db",
    ).fallbackToDestructiveMigration().build()

    @Provides
    @Singleton
    fun provideCachedJobDao(db: AppDatabase): CachedJobDao = db.cachedJobDao()
}
