package com.yourorg.deepfake.data.local

import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.RoomDatabase
import kotlinx.coroutines.flow.Flow

@Entity(tableName = "cached_jobs")
data class CachedJobEntity(
    @PrimaryKey val analysisId: Long,
    val jobId: String?,
    val mediaType: String,
    val status: String,
    val classification: String?,
    val score: Double?,
    val originalFilename: String?,
    val createdAt: String?,
    val detailJson: String,
    val updatedAt: Long,
)

@Dao
interface CachedJobDao {
    @Query("SELECT * FROM cached_jobs ORDER BY analysisId DESC")
    fun observeAll(): Flow<List<CachedJobEntity>>

    @Query("SELECT * FROM cached_jobs WHERE analysisId = :analysisId LIMIT 1")
    suspend fun getById(analysisId: Long): CachedJobEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(entity: CachedJobEntity)

    @Query("DELETE FROM cached_jobs WHERE updatedAt < :cutoffEpochMs")
    suspend fun pruneOlderThan(cutoffEpochMs: Long)

    @Query("DELETE FROM cached_jobs")
    suspend fun clear()
}

@Database(entities = [CachedJobEntity::class], version = 1, exportSchema = false)
abstract class AppDatabase : RoomDatabase() {
    abstract fun cachedJobDao(): CachedJobDao
}
